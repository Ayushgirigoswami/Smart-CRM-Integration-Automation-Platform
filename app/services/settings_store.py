from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import SystemSetting

OUTAGE_KEY = "hubspot_simulate_outage"
SLA_HOURS_KEY = "followup_sla_hours"
CONFLICT_POLICY_KEY = "conflict_resolution_policy"
MERGE_POLICY_KEY = "duplicate_merge_policy"


def get_setting(db: Session, key: str, default: str) -> str:
    row = db.get(SystemSetting, key)
    return row.value if row is not None else default


def set_setting(db: Session, key: str, value: str) -> SystemSetting:
    row = db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=str(value))
        db.add(row)
    else:
        row.value = str(value)
    db.flush()
    return row


def is_hubspot_outage_simulated(db: Session) -> bool:
    return get_setting(db, OUTAGE_KEY, "false").lower() in ("true", "1", "yes", "on")


def set_hubspot_outage_simulated(db: Session, enabled: bool) -> bool:
    set_setting(db, OUTAGE_KEY, "true" if enabled else "false")
    db.commit()
    return enabled


def get_followup_sla_hours(db: Session) -> int:
    default = str(get_settings().FOLLOWUP_SLA_HOURS)
    raw = get_setting(db, SLA_HOURS_KEY, default)
    try:
        val = int(raw)
        return max(1, min(168, val))
    except ValueError:
        return get_settings().FOLLOWUP_SLA_HOURS


def get_conflict_policy(db: Session) -> str:
    return get_setting(db, CONFLICT_POLICY_KEY, get_settings().CONFLICT_RESOLUTION_POLICY)


def get_merge_policy(db: Session) -> str:
    return get_setting(db, MERGE_POLICY_KEY, get_settings().DUPLICATE_MERGE_POLICY)
