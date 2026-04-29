from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import require_admin
from ..db import get_db
from ..schemas import SettingResponse, SettingUpsert

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _row_to_response(row) -> dict:
    return {
        "key": row["Key"],
        "value": row["Value"],
        "description": row["Description"],
        "updated_at": row["UpdatedAt"],
    }


@router.get("", response_model=list[SettingResponse])
def list_settings(
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    rows = db.execute(text("SELECT * FROM dbo.Settings ORDER BY [Key]")).mappings().all()
    return [_row_to_response(r) for r in rows]


@router.get("/{key}", response_model=SettingResponse)
def get_setting(
    key: str,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    row = db.execute(
        text("SELECT * FROM dbo.Settings WHERE [Key] = :k"), {"k": key}
    ).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Setting not found")
    return _row_to_response(row)


@router.put("/{key}", response_model=SettingResponse)
def upsert_setting(
    key: str,
    body: SettingUpsert,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    db.execute(
        text(
            """
            MERGE dbo.Settings WITH (HOLDLOCK) AS tgt
            USING (SELECT :k AS [Key]) AS src ON tgt.[Key] = src.[Key]
            WHEN MATCHED THEN
                UPDATE SET [Value] = :v, Description = :d, UpdatedAt = SYSUTCDATETIME()
            WHEN NOT MATCHED THEN
                INSERT ([Key], [Value], Description) VALUES (:k, :v, :d);
            """
        ),
        {"k": key, "v": body.value, "d": body.description},
    )
    row = db.execute(
        text("SELECT * FROM dbo.Settings WHERE [Key] = :k"), {"k": key}
    ).mappings().first()
    return _row_to_response(row)


@router.delete("/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_setting(
    key: str,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    result = db.execute(text("DELETE FROM dbo.Settings WHERE [Key] = :k"), {"k": key})
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Setting not found")
    return None
