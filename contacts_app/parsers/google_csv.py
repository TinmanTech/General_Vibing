"""
Google Contacts CSV parser.

Google exports contacts as a CSV with numbered multi-value columns, e.g.:
  "Email 1 - Value", "Email 1 - Type", "Email 2 - Value", "Email 2 - Type", ...
  "Phone 1 - Value", "Phone 1 - Type", ...
  "Address 1 - Type", "Address 1 - Formatted", ...
  "Organization 1 - Name", "Organization 1 - Title", ...
"""
from __future__ import annotations

import csv
import re
from typing import Dict, List

from contacts_app.models import (
    Address,
    Contact,
    EmailAddress,
    Organization,
    PhoneNumber,
    SocialProfile,
)
from contacts_app.utils import normalize_phone


def parse_google_csv(filepath: str, source: str = "gmail") -> List[Contact]:
    """Parse a Google Contacts CSV export and return Contact objects."""
    contacts: List[Contact] = []
    with open(filepath, newline="", encoding="utf-8-sig", errors="replace") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                contact = _row_to_contact(row, source)
                contacts.append(contact)
            except Exception as exc:
                print(f"[warning] Skipping malformed row: {exc}")
    return contacts


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #


def _v(row: Dict, key: str) -> str:
    """Safely get and strip a value from a CSV row."""
    return (row.get(key) or "").strip()


def _collect_numbered(row: Dict, prefix: str, value_key: str, type_key: str, max_n: int = 20):
    """Collect numbered multi-value fields like 'Email 1 - Value'."""
    results = []
    for i in range(1, max_n + 1):
        val = _v(row, f"{prefix} {i} - {value_key}")
        if not val:
            break
        typ = _v(row, f"{prefix} {i} - {type_key}").lower() or "other"
        results.append((val, typ))
    return results


def _row_to_contact(row: Dict, source: str) -> Contact:
    contact = Contact(sources=[source])

    # ── Name ──────────────────────────────────────────────────────────
    contact.first_name = _v(row, "Given Name")
    contact.last_name = _v(row, "Family Name")
    contact.middle_name = _v(row, "Additional Name")
    contact.prefix = _v(row, "Name Prefix")
    contact.suffix = _v(row, "Name Suffix")
    contact.nickname = _v(row, "Nickname")

    # Google stores the full display name in "Name"
    name_col = _v(row, "Name")
    contact.display_name = name_col

    # ── Emails ────────────────────────────────────────────────────────
    for value, type_ in _collect_numbered(row, "E-mail", "Value", "Type"):
        if value:
            contact.emails.append(EmailAddress(value=value, type=type_ or "other"))

    # ── Phones ────────────────────────────────────────────────────────
    for value, type_ in _collect_numbered(row, "Phone", "Value", "Type"):
        if value:
            contact.phones.append(
                PhoneNumber(value=value, type=type_ or "other", normalized=normalize_phone(value))
            )

    # ── Addresses ─────────────────────────────────────────────────────
    for i in range(1, 20):
        formatted = _v(row, f"Address {i} - Formatted")
        if not formatted:
            break
        type_ = _v(row, f"Address {i} - Type").lower() or "other"
        street = _v(row, f"Address {i} - Street")
        city = _v(row, f"Address {i} - City")
        state = _v(row, f"Address {i} - Region")
        postal = _v(row, f"Address {i} - Postal Code")
        country = _v(row, f"Address {i} - Country")
        addr = Address(
            formatted=formatted,
            street=street,
            city=city,
            state=state,
            postal_code=postal,
            country=country,
            type=type_,
        )
        if addr.fingerprint():
            contact.addresses.append(addr)

    # ── Organization ──────────────────────────────────────────────────
    for i in range(1, 10):
        org_name = _v(row, f"Organization {i} - Name")
        org_title = _v(row, f"Organization {i} - Title")
        org_dept = _v(row, f"Organization {i} - Department")
        if not (org_name or org_title):
            break
        contact.organizations.append(Organization(name=org_name, title=org_title, department=org_dept))

    # ── Websites / URLs ───────────────────────────────────────────────
    for value, _ in _collect_numbered(row, "Website", "Value", "Type"):
        if value:
            contact.urls.append(value)

    # ── Notes ─────────────────────────────────────────────────────────
    contact.notes = _v(row, "Notes")

    # ── Birthday ──────────────────────────────────────────────────────
    contact.birthday = _v(row, "Birthday")

    # ── Relations / social (Google doesn't export these in CSV natively)
    # but handle if present
    for i in range(1, 10):
        rel_val = _v(row, f"Relation {i} - Value")
        if not rel_val:
            break
        rel_type = _v(row, f"Relation {i} - Type")
        contact.social_profiles.append(SocialProfile(service=rel_type, username=rel_val))

    return contact
