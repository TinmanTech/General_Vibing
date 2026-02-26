"""
Outlook CSV parser.

Outlook exports contacts in its own CSV format with columns like:
  First Name, Middle Name, Last Name, Title, Suffix
  E-mail Address, E-mail 2 Address, E-mail 3 Address
  Primary Phone, Home Phone, Home Phone 2, Mobile Phone, Business Phone, etc.
  Home Address, Home Street, Home City, Home State, Home Postal Code, Home Country
  Business Address, Business Street, Business City, ...
  Company, Job Title, Department
  Notes, Birthday, Web Page
"""
from __future__ import annotations

import csv
from typing import Dict, List

from contacts_app.models import (
    Address,
    Contact,
    EmailAddress,
    Organization,
    PhoneNumber,
)
from contacts_app.utils import normalize_phone


def parse_outlook_csv(filepath: str, source: str = "outlook") -> List[Contact]:
    """Parse an Outlook CSV export and return Contact objects."""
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

# Maps Outlook column → (type label for PhoneNumber)
_PHONE_COLUMNS = [
    ("Mobile Phone", "mobile"),
    ("Primary Phone", "other"),
    ("Home Phone", "home"),
    ("Home Phone 2", "home"),
    ("Business Phone", "work"),
    ("Business Phone 2", "work"),
    ("Other Phone", "other"),
    ("Car Phone", "other"),
    ("ISDN", "other"),
    ("Radio Phone", "other"),
    ("Pager", "pager"),
    ("Home Fax", "fax"),
    ("Business Fax", "fax"),
    ("Other Fax", "fax"),
    ("Callback", "other"),
]

_EMAIL_COLUMNS = [
    ("E-mail Address", "other"),
    ("E-mail 2 Address", "other"),
    ("E-mail 3 Address", "other"),
]


def _v(row: Dict, key: str) -> str:
    return (row.get(key) or "").strip()


def _row_to_contact(row: Dict, source: str) -> Contact:
    contact = Contact(sources=[source])

    # ── Name ──────────────────────────────────────────────────────────
    contact.first_name = _v(row, "First Name")
    contact.middle_name = _v(row, "Middle Name")
    contact.last_name = _v(row, "Last Name")
    contact.prefix = _v(row, "Title")
    contact.suffix = _v(row, "Suffix")
    contact.nickname = _v(row, "Nickname")

    # Build display name
    parts = [p for p in [contact.prefix, contact.first_name, contact.middle_name, contact.last_name, contact.suffix] if p]
    contact.display_name = " ".join(parts)

    # ── Emails ────────────────────────────────────────────────────────
    for col, type_ in _EMAIL_COLUMNS:
        value = _v(row, col)
        if value:
            contact.emails.append(EmailAddress(value=value, type=type_))

    # ── Phones ────────────────────────────────────────────────────────
    for col, type_ in _PHONE_COLUMNS:
        value = _v(row, col)
        if value:
            contact.phones.append(
                PhoneNumber(value=value, type=type_, normalized=normalize_phone(value))
            )

    # ── Addresses ─────────────────────────────────────────────────────
    for prefix, type_ in [("Home", "home"), ("Business", "work"), ("Other", "other")]:
        full = _v(row, f"{prefix} Address")
        street = _v(row, f"{prefix} Street")
        city = _v(row, f"{prefix} City")
        state = _v(row, f"{prefix} State")
        postal = _v(row, f"{prefix} Postal Code")
        country = _v(row, f"{prefix} Country/Region") or _v(row, f"{prefix} Country")
        if any([full, street, city]):
            addr = Address(
                formatted=full,
                street=street,
                city=city,
                state=state,
                postal_code=postal,
                country=country,
                type=type_,
            )
            if not addr.formatted:
                addr.formatted = addr.as_formatted()
            if addr.fingerprint():
                contact.addresses.append(addr)

    # ── Organization ──────────────────────────────────────────────────
    company = _v(row, "Company")
    title = _v(row, "Job Title")
    dept = _v(row, "Department")
    if company or title:
        contact.organizations.append(Organization(name=company, title=title, department=dept))

    # ── Notes ─────────────────────────────────────────────────────────
    contact.notes = _v(row, "Notes")

    # ── Birthday ──────────────────────────────────────────────────────
    contact.birthday = _v(row, "Birthday")

    # ── Web page ──────────────────────────────────────────────────────
    url = _v(row, "Web Page")
    if url:
        contact.urls.append(url)

    return contact
