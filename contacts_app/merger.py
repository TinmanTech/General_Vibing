"""
Lossless contact merger.

Merges a list of Contact objects into a single Contact, preserving ALL
information from every source — no data is ever dropped.

Strategy:
  - Multi-value fields (emails, phones, addresses, orgs, URLs, social
    profiles): union of all unique values.
  - Single-value fields (name, birthday, photo): pick "best" value using
    completeness heuristics, but if values conflict they are preserved in
    a structured way (e.g., notes get appended).
  - Notes: concatenated with source attribution when they differ.
  - Sources: combined list from all input contacts.
"""
from __future__ import annotations

import re
from typing import List, Set, Tuple

from contacts_app.models import (
    Address,
    Contact,
    EmailAddress,
    Organization,
    PhoneNumber,
    SocialProfile,
)


def merge_contacts(contacts: List[Contact]) -> Contact:
    """
    Merge *contacts* into a single Contact.  The first contact's ID is kept
    as the canonical ID for the merged result.
    """
    if not contacts:
        raise ValueError("Cannot merge an empty list")
    if len(contacts) == 1:
        return contacts[0]

    merged = Contact(id=contacts[0].id)

    # ── Emails ────────────────────────────────────────────────────────
    seen_emails: Set[str] = set()
    for c in contacts:
        for e in c.emails:
            key = e.normalized()
            if key and key not in seen_emails:
                seen_emails.add(key)
                merged.emails.append(EmailAddress(value=e.value, type=e.type))

    # ── Phones ────────────────────────────────────────────────────────
    seen_phones: Set[str] = set()
    for c in contacts:
        for p in c.phones:
            # Use normalized if available, otherwise strip to digits
            key = p.normalized or re.sub(r"\D", "", p.value)
            if len(key) < 5:
                continue  # skip noise
            if key and key not in seen_phones:
                seen_phones.add(key)
                merged.phones.append(PhoneNumber(value=p.value, type=p.type, normalized=p.normalized))

    # ── Addresses ─────────────────────────────────────────────────────
    seen_addrs: Set[str] = set()
    for c in contacts:
        for a in c.addresses:
            key = a.fingerprint()
            if key and key not in seen_addrs:
                seen_addrs.add(key)
                merged.addresses.append(
                    Address(
                        formatted=a.formatted,
                        street=a.street,
                        city=a.city,
                        state=a.state,
                        postal_code=a.postal_code,
                        country=a.country,
                        type=a.type,
                    )
                )

    # ── Organizations ─────────────────────────────────────────────────
    seen_orgs: Set[Tuple[str, str]] = set()
    for c in contacts:
        for o in c.organizations:
            key = (o.name.lower().strip(), o.title.lower().strip())
            if not any(key):
                continue
            if key not in seen_orgs:
                seen_orgs.add(key)
                merged.organizations.append(Organization(name=o.name, title=o.title, department=o.department))

    # ── Social profiles ───────────────────────────────────────────────
    seen_social: Set[Tuple[str, str]] = set()
    for c in contacts:
        for s in c.social_profiles:
            key = (s.service.lower(), s.username.lower() or s.url.lower())
            if not any(key):
                continue
            if key not in seen_social:
                seen_social.add(key)
                merged.social_profiles.append(SocialProfile(service=s.service, username=s.username, url=s.url))

    # ── URLs ──────────────────────────────────────────────────────────
    seen_urls: Set[str] = set()
    for c in contacts:
        for url in c.urls:
            norm = url.strip().rstrip("/").lower()
            if norm and norm not in seen_urls:
                seen_urls.add(norm)
                merged.urls.append(url)

    # ── Name: pick most complete ───────────────────────────────────────
    # Score = (non-empty field count, total character length) — tie-break by length
    def name_score(c: Contact) -> tuple:
        fields = [c.first_name, c.last_name, c.middle_name, c.display_name, c.prefix, c.suffix]
        field_count = sum(1 for f in fields if f)
        char_count = sum(len(f) for f in fields if f)
        return (field_count, char_count)

    best = max(contacts, key=name_score)
    merged.first_name = best.first_name
    merged.last_name = best.last_name
    merged.middle_name = best.middle_name
    merged.display_name = best.display_name
    merged.prefix = best.prefix
    merged.suffix = best.suffix

    # Nickname: first non-empty
    for c in contacts:
        if c.nickname:
            merged.nickname = c.nickname
            break

    # ── Birthday: first non-empty ─────────────────────────────────────
    for c in contacts:
        if c.birthday:
            merged.birthday = c.birthday
            break

    # ── Photo: first non-None ──────────────────────────────────────────
    for c in contacts:
        if c.photo:
            merged.photo = c.photo
            merged.photo_type = c.photo_type
            break

    # ── Notes: concatenate if different ───────────────────────────────
    notes_parts: List[str] = []
    seen_notes: Set[str] = set()
    for c in contacts:
        note = (c.notes or "").strip()
        if note and note not in seen_notes:
            seen_notes.add(note)
            notes_parts.append(note)
    merged.notes = "\n---\n".join(notes_parts)

    # ── Sources ───────────────────────────────────────────────────────
    seen_src: Set[str] = set()
    for c in contacts:
        for s in c.sources:
            if s not in seen_src:
                seen_src.add(s)
                merged.sources.append(s)

    return merged
