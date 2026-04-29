from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import get_current_user
from ..db import get_db_autocommit
from ..schemas import CallerState, StartSessionRequest

router = APIRouter(prefix="/api/caller", tags=["caller"])


ALLOWED_ROLES = {"Admin", "Operator"}


def require_caller(user: dict = Depends(get_current_user)) -> dict:
    if user["Role"] not in ALLOWED_ROLES:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Caller access requires Operator or Admin role",
        )
    return user


# ---------- helpers ----------
def _get_active_session(db: Connection, user_id: int) -> Optional[dict]:
    row = db.execute(
        text(
            "SELECT TOP (1) ds.SessionId, ds.DeskId, d.Code, d.NameEn, d.NameAr "
            "FROM dbo.DeskSessions ds "
            "JOIN dbo.Desks d ON d.DeskId = ds.DeskId "
            "WHERE ds.UserId = :uid AND ds.EndedAt IS NULL "
            "ORDER BY ds.StartedAt DESC"
        ),
        {"uid": user_id},
    ).mappings().first()
    return dict(row) if row else None


def _get_current_ticket(db: Connection, desk_id: int) -> Optional[dict]:
    row = db.execute(
        text(
            "SELECT TOP (1) "
            "    t.TicketId, t.TicketNumber, t.Priority, t.Status, "
            "    t.IssuedAt, t.CalledAt, t.CustomerName, t.CustomerPhone, "
            "    t.ServiceId, s.Code AS ServiceCode, s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr "
            "FROM dbo.Tickets t "
            "JOIN dbo.Services s ON s.ServiceId = t.ServiceId "
            "WHERE t.DeskId = :did AND t.Status IN (N'Called', N'Serving') "
            "ORDER BY t.CalledAt DESC"
        ),
        {"did": desk_id},
    ).mappings().first()
    return dict(row) if row else None


def _get_queue(db: Connection, desk_id: int, limit: int = 20) -> list[dict]:
    rows = db.execute(
        text(
            "SELECT TOP (:lim) "
            "    t.TicketId, t.TicketNumber, t.Priority, t.Status, "
            "    t.IssuedAt, t.CalledAt, t.CustomerName, t.CustomerPhone, "
            "    t.ServiceId, s.Code AS ServiceCode, s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr "
            "FROM dbo.Tickets t "
            "JOIN dbo.Services s ON s.ServiceId = t.ServiceId "
            "JOIN dbo.DeskServices dsv ON dsv.ServiceId = t.ServiceId "
            "WHERE t.Status = N'Waiting' AND dsv.DeskId = :did "
            "ORDER BY t.Priority DESC, dsv.Priority DESC, t.IssuedAt ASC, t.TicketId ASC"
        ),
        {"did": desk_id, "lim": limit},
    ).mappings().all()
    return [dict(r) for r in rows]


def _get_queue_size(db: Connection, desk_id: int) -> int:
    return db.execute(
        text(
            "SELECT COUNT(*) FROM dbo.Tickets t "
            "JOIN dbo.DeskServices dsv ON dsv.ServiceId = t.ServiceId "
            "WHERE t.Status = N'Waiting' AND dsv.DeskId = :did"
        ),
        {"did": desk_id},
    ).scalar_one()


def _ticket_dict(row: dict) -> dict:
    return {
        "ticket_id": row["TicketId"],
        "ticket_number": row["TicketNumber"],
        "service_id": row["ServiceId"],
        "service_code": row["ServiceCode"],
        "service_name_en": row["ServiceNameEn"],
        "service_name_ar": row["ServiceNameAr"],
        "priority": row["Priority"],
        "status": row["Status"],
        "issued_at": row["IssuedAt"],
        "called_at": row["CalledAt"],
        "customer_name": row["CustomerName"],
        "customer_phone": row["CustomerPhone"],
    }


def _build_state(db: Connection, user_id: int) -> dict:
    session = _get_active_session(db, user_id)
    if not session:
        return {
            "desk": None,
            "current_ticket": None,
            "queue_size": 0,
            "queue": [],
        }
    desk_info = {
        "desk_id": session["DeskId"],
        "code": session["Code"],
        "name_en": session["NameEn"],
        "name_ar": session["NameAr"],
    }
    desk_id = session["DeskId"]
    current = _get_current_ticket(db, desk_id)
    queue = _get_queue(db, desk_id, 20)
    queue_size = _get_queue_size(db, desk_id)
    return {
        "desk": desk_info,
        "current_ticket": _ticket_dict(current) if current else None,
        "queue_size": queue_size,
        "queue": [_ticket_dict(r) for r in queue],
    }


def _require_active_desk(db: Connection, user_id: int) -> int:
    sess = _get_active_session(db, user_id)
    if not sess:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No active desk session — pick a desk first."
        )
    return sess["DeskId"]


# ---------- endpoints ----------
@router.get("/desks")
def list_active_desks(
    db: Connection = Depends(get_db_autocommit),
    _: dict = Depends(require_caller),
):
    rows = db.execute(
        text(
            "SELECT DeskId, Code, NameEn, NameAr "
            "FROM dbo.Desks WHERE IsActive = 1 "
            "ORDER BY DisplayOrder, Code"
        )
    ).mappings().all()
    return [
        {
            "desk_id": r["DeskId"],
            "code": r["Code"],
            "name_en": r["NameEn"],
            "name_ar": r["NameAr"],
        }
        for r in rows
    ]


@router.get("/state", response_model=CallerState)
def get_state(
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    return _build_state(db, user["UserId"])


@router.post("/sessions", response_model=CallerState)
def start_session(
    body: StartSessionRequest,
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    desk = db.execute(
        text("SELECT DeskId, IsActive FROM dbo.Desks WHERE DeskId = :did"),
        {"did": body.desk_id},
    ).mappings().first()
    if not desk:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desk not found")
    if not desk["IsActive"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Desk is inactive")

    # close any open session for this user (one user, one desk at a time)
    db.execute(
        text(
            "UPDATE dbo.DeskSessions SET EndedAt = SYSUTCDATETIME() "
            "WHERE UserId = :uid AND EndedAt IS NULL"
        ),
        {"uid": user["UserId"]},
    )
    # take over any open session at this desk (handles stale sessions)
    db.execute(
        text(
            "UPDATE dbo.DeskSessions SET EndedAt = SYSUTCDATETIME() "
            "WHERE DeskId = :did AND EndedAt IS NULL"
        ),
        {"did": body.desk_id},
    )
    db.execute(
        text("INSERT INTO dbo.DeskSessions (DeskId, UserId) VALUES (:did, :uid)"),
        {"did": body.desk_id, "uid": user["UserId"]},
    )
    return _build_state(db, user["UserId"])


@router.delete("/sessions", status_code=status.HTTP_204_NO_CONTENT)
def end_session(
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    db.execute(
        text(
            "UPDATE dbo.DeskSessions SET EndedAt = SYSUTCDATETIME() "
            "WHERE UserId = :uid AND EndedAt IS NULL"
        ),
        {"uid": user["UserId"]},
    )
    return None


@router.post("/call-next", response_model=CallerState)
def call_next(
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    desk_id = _require_active_desk(db, user["UserId"])

    # sp_CallNextTicket now atomically:
    #   (1) takes a per-desk applock so two parallel call-next requests serialize,
    #   (2) auto-completes any ticket currently Called/Serving at this desk,
    #   (3) calls the next Waiting ticket and writes the announcement.
    db.execute(
        text(
            "DECLARE @tid BIGINT, @tno NVARCHAR(20); "
            "EXEC dbo.sp_CallNextTicket :did, :uid, @tid OUTPUT, @tno OUTPUT;"
        ),
        {"did": desk_id, "uid": user["UserId"]},
    )

    return _build_state(db, user["UserId"])


@router.post("/recall", response_model=CallerState)
def recall(
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    desk_id = _require_active_desk(db, user["UserId"])
    current = _get_current_ticket(db, desk_id)
    if not current:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No current ticket to recall."
        )
    db.execute(
        text("EXEC dbo.sp_RecallTicket :tid, :uid"),
        {"tid": current["TicketId"], "uid": user["UserId"]},
    )
    return _build_state(db, user["UserId"])


@router.post("/no-show", response_model=CallerState)
def no_show(
    db: Connection = Depends(get_db_autocommit),
    user: dict = Depends(require_caller),
):
    desk_id = _require_active_desk(db, user["UserId"])
    current = _get_current_ticket(db, desk_id)
    if not current:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No current ticket to skip."
        )
    db.execute(
        text("EXEC dbo.sp_FinishTicket :tid, N'NoShow', :uid"),
        {"tid": current["TicketId"], "uid": user["UserId"]},
    )
    return _build_state(db, user["UserId"])
