from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import require_admin
from ..db import get_db
from ..schemas import (
    DeskCreate,
    DeskResponse,
    DeskServiceAssignment,
    DeskServiceResponse,
    DeskUpdate,
)

router = APIRouter(prefix="/api/desks", tags=["desks"])


_FIELD_MAP = {
    "code": "Code",
    "name_en": "NameEn",
    "name_ar": "NameAr",
    "display_order": "DisplayOrder",
    "is_active": "IsActive",
}


def _row_to_response(row) -> dict:
    return {
        "desk_id": row["DeskId"],
        "code": row["Code"],
        "name_en": row["NameEn"],
        "name_ar": row["NameAr"],
        "display_order": row["DisplayOrder"],
        "is_active": bool(row["IsActive"]),
        "created_at": row["CreatedAt"],
        "updated_at": row["UpdatedAt"],
    }


def _get_or_404(db: Connection, desk_id: int) -> dict:
    row = db.execute(
        text("SELECT * FROM dbo.Desks WHERE DeskId = :did"),
        {"did": desk_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desk not found")
    return _row_to_response(row)


def _ensure_service_exists(db: Connection, service_id: int) -> None:
    row = db.execute(
        text("SELECT 1 FROM dbo.Services WHERE ServiceId = :sid"),
        {"sid": service_id},
    ).first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Service {service_id} not found")


# ---------- desk CRUD ----------
@router.get("", response_model=list[DeskResponse])
def list_desks(
    include_inactive: bool = False,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    where = "" if include_inactive else "WHERE IsActive = 1"
    rows = db.execute(
        text(f"SELECT * FROM dbo.Desks {where} ORDER BY DisplayOrder, Code")
    ).mappings().all()
    return [_row_to_response(r) for r in rows]


@router.post("", response_model=DeskResponse, status_code=status.HTTP_201_CREATED)
def create_desk(
    body: DeskCreate,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    exists = db.execute(
        text("SELECT 1 FROM dbo.Desks WHERE Code = :c"), {"c": body.code}
    ).first()
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Desk code '{body.code}' already exists")

    did = db.execute(
        text(
            "INSERT INTO dbo.Desks (Code, NameEn, NameAr, DisplayOrder, IsActive) "
            "OUTPUT inserted.DeskId "
            "VALUES (:code, :name_en, :name_ar, :display_order, :is_active)"
        ),
        body.model_dump(),
    ).scalar_one()
    return _get_or_404(db, did)


@router.get("/{desk_id}", response_model=DeskResponse)
def get_desk(
    desk_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    return _get_or_404(db, desk_id)


@router.patch("/{desk_id}", response_model=DeskResponse)
def update_desk(
    desk_id: int,
    body: DeskUpdate,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(db, desk_id)

    if "code" in fields:
        clash = db.execute(
            text("SELECT 1 FROM dbo.Desks WHERE Code = :c AND DeskId <> :did"),
            {"c": fields["code"], "did": desk_id},
        ).first()
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Desk code '{fields['code']}' already exists")

    set_parts = [f"{_FIELD_MAP[k]} = :{k}" for k in fields if k in _FIELD_MAP]
    set_parts.append("UpdatedAt = SYSUTCDATETIME()")
    set_clause = ", ".join(set_parts)

    params = dict(fields)
    params["did"] = desk_id
    result = db.execute(
        text(f"UPDATE dbo.Desks SET {set_clause} WHERE DeskId = :did"),
        params,
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desk not found")

    return _get_or_404(db, desk_id)


@router.delete("/{desk_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_desk(
    desk_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """Soft delete: marks the desk inactive. Hard delete is not allowed because
    historical Tickets and DeskSessions reference it."""
    result = db.execute(
        text("UPDATE dbo.Desks SET IsActive = 0, UpdatedAt = SYSUTCDATETIME() WHERE DeskId = :did"),
        {"did": desk_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desk not found")
    return None


# ---------- desk <-> service assignments ----------
def _list_desk_services(db: Connection, desk_id: int) -> list[dict]:
    rows = db.execute(
        text(
            "SELECT ds.DeskId, ds.ServiceId, ds.Priority, "
            "       s.Code AS ServiceCode, s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr "
            "FROM dbo.DeskServices ds "
            "JOIN dbo.Services s ON s.ServiceId = ds.ServiceId "
            "WHERE ds.DeskId = :did "
            "ORDER BY ds.Priority DESC, s.DisplayOrder, s.Code"
        ),
        {"did": desk_id},
    ).mappings().all()
    return [
        {
            "desk_id": r["DeskId"],
            "service_id": r["ServiceId"],
            "service_code": r["ServiceCode"],
            "service_name_en": r["ServiceNameEn"],
            "service_name_ar": r["ServiceNameAr"],
            "priority": r["Priority"],
        }
        for r in rows
    ]


@router.get("/{desk_id}/services", response_model=list[DeskServiceResponse])
def list_desk_services(
    desk_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    _get_or_404(db, desk_id)
    return _list_desk_services(db, desk_id)


@router.put("/{desk_id}/services", response_model=list[DeskServiceResponse])
def replace_desk_services(
    desk_id: int,
    assignments: list[DeskServiceAssignment],
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    _get_or_404(db, desk_id)
    for a in assignments:
        _ensure_service_exists(db, a.service_id)

    db.execute(text("DELETE FROM dbo.DeskServices WHERE DeskId = :did"), {"did": desk_id})

    if assignments:
        db.execute(
            text(
                "INSERT INTO dbo.DeskServices (DeskId, ServiceId, Priority) "
                "VALUES (:did, :sid, :priority)"
            ),
            [
                {"did": desk_id, "sid": a.service_id, "priority": a.priority}
                for a in assignments
            ],
        )

    return _list_desk_services(db, desk_id)


@router.post("/{desk_id}/services", response_model=DeskServiceResponse, status_code=status.HTTP_201_CREATED)
def add_desk_service(
    desk_id: int,
    assignment: DeskServiceAssignment,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    _get_or_404(db, desk_id)
    _ensure_service_exists(db, assignment.service_id)

    exists = db.execute(
        text("SELECT 1 FROM dbo.DeskServices WHERE DeskId = :did AND ServiceId = :sid"),
        {"did": desk_id, "sid": assignment.service_id},
    ).first()
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Assignment already exists")

    db.execute(
        text(
            "INSERT INTO dbo.DeskServices (DeskId, ServiceId, Priority) "
            "VALUES (:did, :sid, :priority)"
        ),
        {"did": desk_id, "sid": assignment.service_id, "priority": assignment.priority},
    )

    row = db.execute(
        text(
            "SELECT ds.DeskId, ds.ServiceId, ds.Priority, "
            "       s.Code AS ServiceCode, s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr "
            "FROM dbo.DeskServices ds JOIN dbo.Services s ON s.ServiceId = ds.ServiceId "
            "WHERE ds.DeskId = :did AND ds.ServiceId = :sid"
        ),
        {"did": desk_id, "sid": assignment.service_id},
    ).mappings().first()
    return {
        "desk_id": row["DeskId"],
        "service_id": row["ServiceId"],
        "service_code": row["ServiceCode"],
        "service_name_en": row["ServiceNameEn"],
        "service_name_ar": row["ServiceNameAr"],
        "priority": row["Priority"],
    }


@router.delete("/{desk_id}/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_desk_service(
    desk_id: int,
    service_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    result = db.execute(
        text("DELETE FROM dbo.DeskServices WHERE DeskId = :did AND ServiceId = :sid"),
        {"did": desk_id, "sid": service_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found")
    return None
