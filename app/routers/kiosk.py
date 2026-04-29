from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import get_db, get_db_autocommit

router = APIRouter(prefix="/api/kiosk", tags=["kiosk"])


class KioskService(BaseModel):
    service_id: int
    code: str
    name_en: str
    name_ar: Optional[str]
    description: Optional[str]
    display_order: int
    queue_size: int


class IssueRequest(BaseModel):
    service_code: str = Field(..., min_length=1, max_length=10)
    customer_name: Optional[str] = Field(None, max_length=100)
    customer_phone: Optional[str] = Field(None, max_length=30)


class IssueResponse(BaseModel):
    ticket_id: int
    ticket_number: str
    service_id: int
    service_code: str
    service_name_en: str
    service_name_ar: Optional[str]
    queue_position: int  # 1-based — this ticket is position N in line
    queue_size: int      # total waiting tickets for the same service
    issued_at: str       # ISO 8601


@router.get("/services", response_model=list[KioskService])
def list_services(db: Connection = Depends(get_db)):
    """Public list of services that can issue a ticket — used by the
    customer-facing kiosk to render the service buttons. Includes a live
    queue count so the kiosk can preview waiting time."""
    rows = db.execute(
        text(
            """
            SELECT s.ServiceId, s.Code, s.NameEn, s.NameAr, s.Description,
                   s.DisplayOrder,
                   ISNULL(q.QueueSize, 0) AS QueueSize
            FROM dbo.Services s
            OUTER APPLY (
                SELECT COUNT(*) AS QueueSize
                FROM dbo.Tickets t
                WHERE t.ServiceId = s.ServiceId AND t.Status = N'Waiting'
            ) q
            WHERE s.IsActive = 1
            ORDER BY s.DisplayOrder, s.Code
            """
        )
    ).mappings().all()
    return [
        {
            "service_id": r["ServiceId"],
            "code": r["Code"],
            "name_en": r["NameEn"],
            "name_ar": r["NameAr"],
            "description": r["Description"],
            "display_order": r["DisplayOrder"],
            "queue_size": int(r["QueueSize"]),
        }
        for r in rows
    ]


@router.post("/tickets", response_model=IssueResponse)
def issue_ticket(
    body: IssueRequest,
    db: Connection = Depends(get_db_autocommit),
):
    issued = db.execute(
        text(
            "DECLARE @tid BIGINT, @tno NVARCHAR(20); "
            "EXEC dbo.sp_IssueTicket "
            "  @ServiceCode = :code, "
            "  @Priority = :priority, "
            "  @CustomerName = :cname, "
            "  @CustomerPhone = :cphone, "
            "  @TicketId = @tid OUTPUT, "
            "  @TicketNumber = @tno OUTPUT; "
            "SELECT @tid AS TicketId, @tno AS TicketNumber;"
        ),
        {
            "code": body.service_code,
            "priority": 0,
            "cname": body.customer_name,
            "cphone": body.customer_phone,
        },
    ).mappings().first()

    if not issued or issued["TicketId"] is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Could not issue ticket for service '{body.service_code}'",
        )

    ticket_id = int(issued["TicketId"])

    info = db.execute(
        text(
            """
            SELECT
                t.TicketNumber, t.IssuedAt,
                s.ServiceId, s.Code AS ServiceCode,
                s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr,
                (SELECT COUNT(*) FROM dbo.Tickets x
                   WHERE x.ServiceId = s.ServiceId AND x.Status = N'Waiting') AS QueueSize,
                (SELECT COUNT(*) FROM dbo.Tickets x
                   WHERE x.ServiceId = s.ServiceId AND x.Status = N'Waiting'
                     AND (x.IssuedAt < t.IssuedAt
                          OR (x.IssuedAt = t.IssuedAt AND x.TicketId < t.TicketId))) AS Ahead
            FROM dbo.Tickets t
            JOIN dbo.Services s ON s.ServiceId = t.ServiceId
            WHERE t.TicketId = :tid
            """
        ),
        {"tid": ticket_id},
    ).mappings().first()

    if not info:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Issued ticket lookup failed")

    return {
        "ticket_id": ticket_id,
        "ticket_number": info["TicketNumber"],
        "service_id": info["ServiceId"],
        "service_code": info["ServiceCode"],
        "service_name_en": info["ServiceNameEn"],
        "service_name_ar": info["ServiceNameAr"],
        "queue_position": int(info["Ahead"]) + 1,
        "queue_size": int(info["QueueSize"]),
        "issued_at": info["IssuedAt"].isoformat(),
    }
