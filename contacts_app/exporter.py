"""
Exporters — write contacts to vCard (.vcf) or CSV.

vCard output is compatible with Gmail, Apple Contacts, and Outlook imports.
"""
from __future__ import annotations

import base64
import csv
import io
from typing import List

from contacts_app.models import Contact


# ─────────────────────────────────────────────────────────────────────────────
# vCard export
# ─────────────────────────────────────────────────────────────────────────────


def export_vcard(contacts: List[Contact], filepath: str) -> None:
    """Write all contacts to a single .vcf file (vCard 3.0)."""
    with open(filepath, "w", encoding="utf-8") as fh:
        for contact in contacts:
            fh.write(_contact_to_vcard(contact))
            fh.write("\n")


def _fold(line: str) -> str:
    """Fold long vCard lines at 75 chars per RFC 6350."""
    if len(line.encode("utf-8")) <= 75:
        return line
    result = []
    while len(line.encode("utf-8")) > 75:
        # Take up to 75 bytes (careful with multibyte)
        chunk = line[:75]
        while len(chunk.encode("utf-8")) > 75:
            chunk = chunk[:-1]
        result.append(chunk)
        line = " " + line[len(chunk):]
    result.append(line)
    return "\r\n".join(result)


def _esc(value: str) -> str:
    """Escape special characters for vCard property values."""
    return value.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def _contact_to_vcard(c: Contact) -> str:
    lines: List[str] = ["BEGIN:VCARD", "VERSION:3.0"]

    # FN (required)
    display = c.full_name() or "Unknown"
    lines.append(f"FN:{_esc(display)}")

    # N: last;first;middle;prefix;suffix
    lines.append(
        f"N:{_esc(c.last_name)};{_esc(c.first_name)};{_esc(c.middle_name)};{_esc(c.prefix)};{_esc(c.suffix)}"
    )

    if c.nickname:
        lines.append(f"NICKNAME:{_esc(c.nickname)}")

    # Emails
    for email in c.emails:
        type_str = email.type.upper() if email.type else "OTHER"
        lines.append(f"EMAIL;TYPE={type_str}:{_esc(email.value)}")

    # Phones
    for phone in c.phones:
        type_str = phone.type.upper() if phone.type else "OTHER"
        lines.append(f"TEL;TYPE={type_str}:{_esc(phone.value)}")

    # Addresses
    for addr in c.addresses:
        type_str = addr.type.upper() if addr.type else "OTHER"
        # ADR: po-box;extended;street;city;region;postal;country
        lines.append(
            f"ADR;TYPE={type_str}:;;{_esc(addr.street)};{_esc(addr.city)};{_esc(addr.state)};{_esc(addr.postal_code)};{_esc(addr.country)}"
        )
        if addr.formatted:
            lines.append(f"LABEL;TYPE={type_str}:{_esc(addr.formatted)}")

    # Organizations
    for org in c.organizations:
        if org.name or org.department:
            dept_part = f";{_esc(org.department)}" if org.department else ""
            lines.append(f"ORG:{_esc(org.name)}{dept_part}")
        if org.title:
            lines.append(f"TITLE:{_esc(org.title)}")

    # Birthday
    if c.birthday:
        lines.append(f"BDAY:{_esc(c.birthday)}")

    # URLs
    for url in c.urls:
        lines.append(f"URL:{_esc(url)}")

    # Social profiles
    for sp in c.social_profiles:
        if sp.url:
            lines.append(f"URL;TYPE={sp.service.upper()}:{_esc(sp.url)}")
        elif sp.username:
            lines.append(f"X-SOCIALPROFILE;TYPE={sp.service.upper()}:{_esc(sp.username)}")

    # Notes
    if c.notes:
        lines.append(f"NOTE:{_esc(c.notes)}")

    # Sources
    if c.sources:
        lines.append(f"X-SOURCES:{_esc(','.join(c.sources))}")

    # UID
    lines.append(f"UID:{c.id}")

    # Photo
    if c.photo:
        photo_type = (c.photo_type or "jpeg").upper()
        b64 = base64.b64encode(c.photo).decode("ascii")
        # Write in folded chunks
        lines.append(f"PHOTO;ENCODING=b;TYPE={photo_type}:{b64}")

    lines.append("END:VCARD")
    return "\r\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# CSV export
# ─────────────────────────────────────────────────────────────────────────────

# Maximum number of each multi-value field to include in CSV
_MAX_EMAILS = 5
_MAX_PHONES = 5
_MAX_ADDRESSES = 3
_MAX_ORGS = 2
_MAX_URLS = 3


def export_csv(contacts: List[Contact], filepath: str) -> None:
    """Write all contacts to a CSV file (Google Contacts–compatible format)."""
    fieldnames = _csv_headers()
    with open(filepath, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for contact in contacts:
            writer.writerow(_contact_to_csv_row(contact))


def _csv_headers() -> List[str]:
    headers = [
        "Name", "Given Name", "Additional Name", "Family Name",
        "Name Prefix", "Name Suffix", "Nickname", "Birthday", "Notes",
    ]
    for i in range(1, _MAX_EMAILS + 1):
        headers += [f"E-mail {i} - Value", f"E-mail {i} - Type"]
    for i in range(1, _MAX_PHONES + 1):
        headers += [f"Phone {i} - Value", f"Phone {i} - Type"]
    for i in range(1, _MAX_ADDRESSES + 1):
        headers += [
            f"Address {i} - Type",
            f"Address {i} - Formatted",
            f"Address {i} - Street",
            f"Address {i} - City",
            f"Address {i} - Region",
            f"Address {i} - Postal Code",
            f"Address {i} - Country",
        ]
    for i in range(1, _MAX_ORGS + 1):
        headers += [f"Organization {i} - Name", f"Organization {i} - Title", f"Organization {i} - Department"]
    for i in range(1, _MAX_URLS + 1):
        headers += [f"Website {i} - Value", f"Website {i} - Type"]
    headers.append("Sources")
    return headers


def _contact_to_csv_row(c: Contact) -> dict:
    row: dict = {
        "Name": c.full_name(),
        "Given Name": c.first_name,
        "Additional Name": c.middle_name,
        "Family Name": c.last_name,
        "Name Prefix": c.prefix,
        "Name Suffix": c.suffix,
        "Nickname": c.nickname,
        "Birthday": c.birthday,
        "Notes": c.notes,
        "Sources": ", ".join(c.sources),
    }

    for i, email in enumerate(c.emails[:_MAX_EMAILS], 1):
        row[f"E-mail {i} - Value"] = email.value
        row[f"E-mail {i} - Type"] = email.type

    for i, phone in enumerate(c.phones[:_MAX_PHONES], 1):
        row[f"Phone {i} - Value"] = phone.value
        row[f"Phone {i} - Type"] = phone.type

    for i, addr in enumerate(c.addresses[:_MAX_ADDRESSES], 1):
        row[f"Address {i} - Type"] = addr.type
        row[f"Address {i} - Formatted"] = addr.formatted
        row[f"Address {i} - Street"] = addr.street
        row[f"Address {i} - City"] = addr.city
        row[f"Address {i} - Region"] = addr.state
        row[f"Address {i} - Postal Code"] = addr.postal_code
        row[f"Address {i} - Country"] = addr.country

    for i, org in enumerate(c.organizations[:_MAX_ORGS], 1):
        row[f"Organization {i} - Name"] = org.name
        row[f"Organization {i} - Title"] = org.title
        row[f"Organization {i} - Department"] = org.department

    for i, url in enumerate(c.urls[:_MAX_URLS], 1):
        row[f"Website {i} - Value"] = url
        row[f"Website {i} - Type"] = "other"

    return row
