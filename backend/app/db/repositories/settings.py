"""System settings key/value persistence."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import SystemSetting


def get_setting(session: Session, key: str) -> Any | None:
    row = session.scalar(select(SystemSetting).where(SystemSetting.setting_key == key))
    return None if row is None else row.setting_value


def set_setting(
    session: Session,
    key: str,
    value: Any,
    *,
    description: str | None = None,
    updated_by: uuid.UUID | None = None,
) -> SystemSetting:
    row = session.scalar(select(SystemSetting).where(SystemSetting.setting_key == key))
    if row is None:
        row = SystemSetting(
            setting_key=key,
            setting_value=value,
            description=description,
            updated_by=updated_by,
        )
        session.add(row)
    else:
        row.setting_value = value
        if description is not None:
            row.description = description
        if updated_by is not None:
            row.updated_by = updated_by
    session.flush()
    return row
