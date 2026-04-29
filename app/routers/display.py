from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import get_current_user
from ..db import get_db

router = APIRouter(prefix="/api/display", tags=["display"])


ALLOWED_ROLES = {"Admin", "Display"}


def require_display(user: dict = Depends(get_current_user)) -> dict:
    if user["Role"] not in ALLOWED_ROLES:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Display access requires Display or Admin role",
        )
    return user


@router.get("/state")
def state(
    limit: int = Query(8, ge=1, le=50),
    db: Connection = Depends(get_db),
    _: dict = Depends(require_display),
):
    """Snapshot for the TV display:
    - latest_announcement_id: the highest AnnouncementId so far (cursor for streaming)
    - current_calls: tickets currently in 'Called' / 'Serving' state across all desks,
      most recently called first.
    """
    latest = db.execute(
        text("SELECT ISNULL(MAX(AnnouncementId), 0) FROM dbo.Announcements")
    ).scalar_one()

    rows = db.execute(
        text(
            "SELECT TOP (:lim) "
            "  t.TicketId, t.TicketNumber, t.Priority, t.CalledAt, "
            "  t.DeskId, d.Code AS DeskCode, d.NameEn AS DeskNameEn, d.NameAr AS DeskNameAr, "
            "  t.ServiceId, s.Code AS ServiceCode, s.NameEn AS ServiceNameEn, s.NameAr AS ServiceNameAr "
            "FROM dbo.Tickets t "
            "JOIN dbo.Desks d ON d.DeskId = t.DeskId "
            "JOIN dbo.Services s ON s.ServiceId = t.ServiceId "
            "WHERE t.Status IN (N'Called', N'Serving') "
            "ORDER BY t.CalledAt DESC"
        ),
        {"lim": limit},
    ).mappings().all()

    return {
        "latest_announcement_id": latest,
        "current_calls": [
            {
                "ticket_id": r["TicketId"],
                "ticket_number": r["TicketNumber"],
                "priority": r["Priority"],
                "called_at": r["CalledAt"],
                "desk_id": r["DeskId"],
                "desk_code": r["DeskCode"],
                "desk_name_en": r["DeskNameEn"],
                "desk_name_ar": r["DeskNameAr"],
                "service_id": r["ServiceId"],
                "service_code": r["ServiceCode"],
                "service_name_en": r["ServiceNameEn"],
                "service_name_ar": r["ServiceNameAr"],
            }
            for r in rows
        ],
    }


@router.get("/announcements")
def announcements(
    after_id: int = 0,
    limit: int = Query(20, ge=1, le=100),
    db: Connection = Depends(get_db),
    _: dict = Depends(require_display),
):
    """Stream cursor: returns Announcements with id > after_id, oldest first.

    The TV passes the highest announcement_id it has displayed; the response
    is the new ones since then (Calls and Recalls). Each row is fully
    denormalized so the display does not need to join.
    """
    rows = db.execute(
        text(
            "SELECT TOP (:lim) "
            "  AnnouncementId, TicketId, DeskId, ServiceId, "
            "  TicketNumber, DeskCode, DeskNameEn, DeskNameAr, "
            "  ServiceNameEn, ServiceNameAr, AnnouncementType, RepeatCount, AnnouncedAt "
            "FROM dbo.Announcements "
            "WHERE AnnouncementId > :after "
            "ORDER BY AnnouncementId ASC"
        ),
        {"after": after_id, "lim": limit},
    ).mappings().all()

    return [
        {
            "announcement_id": r["AnnouncementId"],
            "ticket_id": r["TicketId"],
            "desk_id": r["DeskId"],
            "service_id": r["ServiceId"],
            "ticket_number": r["TicketNumber"],
            "desk_code": r["DeskCode"],
            "desk_name_en": r["DeskNameEn"],
            "desk_name_ar": r["DeskNameAr"],
            "service_name_en": r["ServiceNameEn"],
            "service_name_ar": r["ServiceNameAr"],
            "announcement_type": r["AnnouncementType"],
            "repeat_count": r["RepeatCount"],
            "announced_at": r["AnnouncedAt"],
        }
        for r in rows
    ]
