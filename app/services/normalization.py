import hashlib
import json
import re


def normalize_email(email: str) -> str:
    """Normalize email for reliable duplicate detection.

    - Lowercases and trims whitespace.
    - Strips '+alias' sub-addressing (e.g., rahul+demo@example.com -> rahul@example.com).
    - Removes dots in local-part for gmail.com / googlemail.com.
    """
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return cleaned
    local, domain = cleaned.rsplit("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def normalize_phone(phone: str | None) -> str | None:
    """Strip formatting characters to keep a comparable canonical digit string."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7:
        return None
    # Keep last 10 digits if longer than 10 (handles +91 / +1 prefixes consistently)
    if len(digits) > 10:
        return digits[-10:]
    return digits


def split_name(full_name: str) -> tuple[str, str]:
    cleaned = " ".join((full_name or "").strip().split())
    if not cleaned:
        return ("", "")
    parts = cleaned.split(" ", 1)
    return (parts[0], parts[1] if len(parts) > 1 else "")


def compute_lead_hash(
    *,
    name: str | None,
    email: str | None,
    phone: str | None,
    company: str | None,
    job_title: str | None,
    status: str | None = None,
) -> str:
    """Deterministic fingerprint of core CRM fields for bidirectional loop prevention."""
    canonical = {
        "name": (name or "").strip().lower(),
        "email": normalize_email(email or ""),
        "phone": normalize_phone(phone) or "",
        "company": (company or "").strip().lower(),
        "job_title": (job_title or "").strip().lower(),
        "status": (status or "").strip().lower(),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
