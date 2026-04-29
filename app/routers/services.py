from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import require_admin
from ..db import get_db
from ..schemas import ServiceCreate, ServiceResponse, ServiceUpdate

router = APIRouter(prefix="/api/services", tags=["services"])


_FIELD_MAP = {
    "code": "Code",
    "name_en": "NameEn",
    "name_ar": "NameAr",
    "description": "Description",
    "display_order": "DisplayOrder",
    "is_active": "IsActive",
}


def _row_to_response(row) -> dict:
    return {
        "service_id": row["ServiceId"],
        "code": row["Code"],
        "name_en": row["NameEn"],
        "name_ar": row["NameAr"],
        "description": row["Description"],
        "display_order": row["DisplayOrder"],
        "is_active": bool(row["IsActive"]),
        "created_at": row["CreatedAt"],
        "updated_at": row["UpdatedAt"],
    }


def _get_or_404(db: Connection, service_id: int) -> dict:
    row = db.execute(
        text("SELECT * FROM dbo.Services WHERE ServiceId = :sid"),
        {"sid": service_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return _row_to_response(row)


@router.get("", response_model=list[ServiceResponse])
def list_services(
    include_inactive: bool = False,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    where = "" if include_inactive else "WHERE IsActive = 1"
    rows = db.execute(
        text(f"SELECT * FROM dbo.Services {where} ORDER BY DisplayOrder, Code")
    ).mappings().all()
    return [_row_to_response(r) for r in rows]


@router.post("", response_model=ServiceResponse, status_code=status.HTTP_201_CREATED)
def create_service(
    body: ServiceCreate,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    exists = db.execute(
        text("SELECT 1 FROM dbo.Services WHERE Code = :c"), {"c": body.code}
    ).first()
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Service code '{body.code}' already exists")

    sid = db.execute(
        text(
            "INSERT INTO dbo.Services (Code, NameEn, NameAr, Description, DisplayOrder, IsActive) "
            "OUTPUT inserted.ServiceId "
            "VALUES (:code, :name_en, :name_ar, :description, :display_order, :is_active)"
        ),
        body.model_dump(),
    ).scalar_one()

    return _get_or_404(db, sid)


@router.get("/{service_id}", response_model=ServiceResponse)
def get_service(
    service_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    return _get_or_404(db, service_id)


@router.patch("/{service_id}", response_model=ServiceResponse)
def update_service(
    service_id: int,
    body: ServiceUpdate,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(db, service_id)

    if "code" in fields:
        clash = db.execute(
            text("SELECT 1 FROM dbo.Services WHERE Code = :c AND ServiceId <> :sid"),
            {"c": fields["code"], "sid": service_id},
        ).first()
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Service code '{fields['code']}' already exists")

    set_parts = [f"{_FIELD_MAP[k]} = :{k}" for k in fields if k in _FIELD_MAP]
    set_parts.append("UpdatedAt = SYSUTCDATETIME()")
    set_clause = ", ".join(set_parts)

    params = dict(fields)
    params["sid"] = service_id
    result = db.execute(
        text(f"UPDATE dbo.Services SET {set_clause} WHERE ServiceId = :sid"),
        params,
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")

    return _get_or_404(db, service_id)


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(
    service_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """Soft delete: marks the service inactive. Hard delete is not allowed because
    historical Tickets reference the service."""
    result = db.execute(
        text("UPDATE dbo.Services SET IsActive = 0, UpdatedAt = SYSUTCDATETIME() WHERE ServiceId = :sid"),
        {"sid": service_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return None
