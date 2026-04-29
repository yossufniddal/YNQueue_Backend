from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from ..auth import require_admin
from ..db import get_db
from ..schemas import (
    BulkDeleteRequest,
    BulkDeleteResponse,
    TicketListResponse,
)

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


VALID_STATUSES = {
    "Waiting",
    "Called",
    "Serving",
    "Completed",
    "NoShow",
    "Cancelled",
    "Transferred",
}


def _row_to_item(row) -> dict:
    return {
        "ticket_id": row["TicketId"],
        "ticket_number": row["TicketNumber"],
        "sequence": row["Sequence"],
        "service_id": row["ServiceId"],
        "service_code": row["ServiceCode"],
        "service_name_en": row["ServiceNameEn"],
        "priority": row["Priority"],
        "status": row["Status"],
        "issued_at": row["IssuedAt"],
        "called_at": row["CalledAt"],
        "served_at": row["ServedAt"],
        "completed_at": row["CompletedAt"],
        "desk_id": row["DeskId"],
        "desk_code": row["DeskCode"],
        "user_id": row["UserId"],
        "username": row["Username"],
        "customer_name": row["CustomerName"],
        "customer_phone": row["CustomerPhone"],
        "notes": row["Notes"],
    }


@router.get("", response_model=TicketListResponse)
def list_tickets(
    status_: Optional[str] = Query(None, alias="status"),
    service_id: Optional[int] = None,
    desk_id: Optional[int] = None,
    issued_from: Optional[date] = None,
    issued_to: Optional[date] = None,
    q: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    where: list[str] = []
    params: dict = {}

    if status_:
        if status_ not in VALID_STATUSES:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, f"Invalid status: {status_}"
            )
        where.append("t.Status = :status")
        params["status"] = status_

    if service_id is not None:
        where.append("t.ServiceId = :service_id")
        params["service_id"] = service_id

    if desk_id is not None:
        where.append("t.DeskId = :desk_id")
        params["desk_id"] = desk_id

    if issued_from is not None:
        where.append("t.IssuedAt >= :issued_from")
        params["issued_from"] = issued_from

    if issued_to is not None:
        where.append("t.IssuedAt < DATEADD(day, 1, :issued_to)")
        params["issued_to"] = issued_to

    if q:
        where.append(
            "(t.TicketNumber LIKE :q OR t.CustomerName LIKE :q OR t.CustomerPhone LIKE :q)"
        )
        params["q"] = f"%{q}%"

    where_clause = ("WHERE " + " AND ".join(where)) if where else ""

    total = db.execute(
        text(f"SELECT COUNT(*) FROM dbo.Tickets t {where_clause}"), params
    ).scalar_one()

    list_params = dict(params)
    list_params["limit"] = limit
    list_params["offset"] = offset

    rows = db.execute(
        text(
            f"""
            SELECT
                t.TicketId, t.TicketNumber, t.Sequence, t.Priority, t.Status,
                t.IssuedAt, t.CalledAt, t.ServedAt, t.CompletedAt,
                t.CustomerName, t.CustomerPhone, t.Notes,
                t.ServiceId, s.Code AS ServiceCode, s.NameEn AS ServiceNameEn,
                t.DeskId, d.Code AS DeskCode,
                t.UserId, u.Username
            FROM dbo.Tickets t
            JOIN dbo.Services s ON s.ServiceId = t.ServiceId
            LEFT JOIN dbo.Desks d ON d.DeskId = t.DeskId
            LEFT JOIN dbo.Users u ON u.UserId = t.UserId
            {where_clause}
            ORDER BY t.IssuedAt DESC, t.TicketId DESC
            OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY
            """
        ),
        list_params,
    ).mappings().all()

    return {
        "items": [_row_to_item(r) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.delete("/{ticket_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ticket(
    ticket_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    db.execute(
        text("DELETE FROM dbo.Announcements WHERE TicketId = :tid"),
        {"tid": ticket_id},
    )
    result = db.execute(
        text("DELETE FROM dbo.Tickets WHERE TicketId = :tid"),
        {"tid": ticket_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return None


@router.post("/bulk-delete", response_model=BulkDeleteResponse)
def bulk_delete(
    body: BulkDeleteRequest,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    db.execute(
        text("DELETE FROM dbo.Announcements WHERE TicketId IN :ids").bindparams(
            bindparam("ids", expanding=True)
        ),
        {"ids": body.ticket_ids},
    )
    result = db.execute(
        text("DELETE FROM dbo.Tickets WHERE TicketId IN :ids").bindparams(
            bindparam("ids", expanding=True)
        ),
        {"ids": body.ticket_ids},
    )
    return {"deleted": result.rowcount}
