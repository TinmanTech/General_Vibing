"""
vCard parser — supports vCard 2.1, 3.0, and 4.0.
Used for Gmail (.vcf exports), Apple Contacts (.vcf), and Outlook (.vcf).
"""
from __future__ import annotations

import re
from typing import List

try:
    import vobject
except ImportError:
    vobject = None  # type: ignore

from contacts_app.models import (
    Address,
    Contact,
    EmailAddress,
    Organization,
    PhoneNumber,
    SocialProfile,
)
from contacts_app.utils import normalize_phone


def parse_vcard_file(filepath: str, source: str = "vcard") -> List[Contact]:
    """Parse a .vcf file and return a list of Contact objects."""
    if vobject is None:
        raise ImportError("vobject is required: pip install vobject")

    contacts: List[Contact] = []
    with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()

    # vobject.readComponents is a generator
    for vcard in vobject.readComponents(content):
        try:
            contact = _vcard_to_contact(vcard, source)
            contacts.append(contact)
        except Exception as exc:
            # Skip malformed cards but don't crash
            print(f"[warning] Skipping malformed vCard: {exc}")

    return contacts


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #


def _get_param(component, param_name: str, default: str = "other") -> str:
    """Safely extract a TYPE (or other) param from a vobject component."""
    try:
        params = getattr(component, "params", {})
        values = params.get(param_name.upper(), [])
        if isinstance(values, list) and values:
            return values[0].lower()
        elif isinstance(values, str):
            return values.lower()
    except Exception:
        pass
    return default


def _vcard_to_contact(vcard, source: str) -> Contact:
    contact = Contact(sources=[source])

    # ── Name ──────────────────────────────────────────────────────────
    if hasattr(vcard, "n"):
        n = vcard.n.value
        contact.first_name = (n.given or "").strip()
        contact.last_name = (n.family or "").strip()
        contact.middle_name = (n.additional or "").strip()
        contact.prefix = (n.prefix or "").strip()
        contact.suffix = (n.suffix or "").strip()

    if hasattr(vcard, "fn"):
        contact.display_name = (vcard.fn.value or "").strip()

    if hasattr(vcard, "nickname"):
        contact.nickname = (vcard.nickname.value or "").strip()

    # ── Emails ────────────────────────────────────────────────────────
    for comp in vcard.contents.get("email", []):
        value = (comp.value or "").strip()
        if not value:
            continue
        type_ = _get_param(comp, "TYPE", "other")
        contact.emails.append(EmailAddress(value=value, type=type_))

    # ── Phones ────────────────────────────────────────────────────────
    for comp in vcard.contents.get("tel", []):
        value = (comp.value or "").strip()
        if not value:
            continue
        type_ = _get_param(comp, "TYPE", "other")
        phone = PhoneNumber(value=value, type=type_, normalized=normalize_phone(value))
        contact.phones.append(phone)

    # ── Addresses ─────────────────────────────────────────────────────
    for comp in vcard.contents.get("adr", []):
        a = comp.value
        type_ = _get_param(comp, "TYPE", "other")
        # vobject ADR: (po_box, extended, street, city, region, postal, country)
        street = " ".join(filter(None, [getattr(a, "box", ""), getattr(a, "extended", ""), getattr(a, "street", "")])).strip()
        addr = Address(
            street=street,
            city=getattr(a, "city", "") or "",
            state=getattr(a, "region", "") or "",
            postal_code=getattr(a, "code", "") or "",
            country=getattr(a, "country", "") or "",
            type=type_,
        )
        # Build formatted string
        addr.formatted = addr.as_formatted()
        if addr.fingerprint():
            contact.addresses.append(addr)

    # ── Organization ──────────────────────────────────────────────────
    org_names: List[str] = []
    if hasattr(vcard, "org"):
        v = vcard.org.value
        if isinstance(v, list):
            org_names = [s for s in v if s]
        else:
            org_names = [v] if v else []

    title = ""
    if hasattr(vcard, "title"):
        title = (vcard.title.value or "").strip()

    dept = ""
    if org_names:
        name = org_names[0]
        dept = org_names[1] if len(org_names) > 1 else ""
        contact.organizations.append(Organization(name=name, title=title, department=dept))
    elif title:
        contact.organizations.append(Organization(title=title))

    # ── Notes ─────────────────────────────────────────────────────────
    if hasattr(vcard, "note"):
        contact.notes = (vcard.note.value or "").strip()

    # ── Birthday ──────────────────────────────────────────────────────
    if hasattr(vcard, "bday"):
        bday_val = vcard.bday.value
        if bday_val:
            import datetime as _dt
            if isinstance(bday_val, (_dt.date, _dt.datetime)):
                contact.birthday = bday_val.strftime("%Y-%m-%d")
            else:
                contact.birthday = str(bday_val).strip()

    # ── URLs ──────────────────────────────────────────────────────────
    for comp in vcard.contents.get("url", []):
        url = (comp.value or "").strip()
        if url:
            contact.urls.append(url)

    # ── Social profiles (Apple X-SOCIALPROFILE) ───────────────────────
    for comp in vcard.contents.get("x-socialprofile", []):
        value = (comp.value or "").strip()
        service = _get_param(comp, "TYPE", "")
        if not service:
            # Try x-service param (Apple)
            try:
                service = comp.params.get("X-SERVICE-TYPE", [""])[0]
            except Exception:
                pass
        contact.social_profiles.append(SocialProfile(service=service.lower(), username=value))

    # ── IMPP (instant messaging) ──────────────────────────────────────
    for comp in vcard.contents.get("impp", []):
        value = (comp.value or "").strip()
        if value:
            contact.social_profiles.append(SocialProfile(service="impp", url=value))

    # ── Photo ─────────────────────────────────────────────────────────
    if hasattr(vcard, "photo"):
        try:
            photo_data = vcard.photo.value
            if isinstance(photo_data, str):
                import base64
                contact.photo = base64.b64decode(photo_data)
            elif isinstance(photo_data, bytes):
                contact.photo = photo_data
            contact.photo_type = _get_param(vcard.photo, "TYPE", "jpeg")
        except Exception:
            pass

    return contact
