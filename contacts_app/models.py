"""
Contact data models for the contacts dedup/merge app.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class EmailAddress:
    value: str
    type: str = "other"  # home, work, other

    def normalized(self) -> str:
        return self.value.lower().strip()

    def to_dict(self) -> Dict:
        return {"value": self.value, "type": self.type}

    @classmethod
    def from_dict(cls, d: Dict) -> "EmailAddress":
        return cls(value=d["value"], type=d.get("type", "other"))


@dataclass
class PhoneNumber:
    value: str
    type: str = "other"  # mobile, home, work, fax, other
    normalized: str = ""  # E.164 format when available

    def to_dict(self) -> Dict:
        return {"value": self.value, "type": self.type, "normalized": self.normalized}

    @classmethod
    def from_dict(cls, d: Dict) -> "PhoneNumber":
        return cls(value=d["value"], type=d.get("type", "other"), normalized=d.get("normalized", ""))


@dataclass
class Address:
    formatted: str = ""
    street: str = ""
    city: str = ""
    state: str = ""
    postal_code: str = ""
    country: str = ""
    type: str = "other"  # home, work, other

    def to_dict(self) -> Dict:
        return {
            "formatted": self.formatted,
            "street": self.street,
            "city": self.city,
            "state": self.state,
            "postal_code": self.postal_code,
            "country": self.country,
            "type": self.type,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "Address":
        return cls(
            formatted=d.get("formatted", ""),
            street=d.get("street", ""),
            city=d.get("city", ""),
            state=d.get("state", ""),
            postal_code=d.get("postal_code", ""),
            country=d.get("country", ""),
            type=d.get("type", "other"),
        )

    def as_formatted(self) -> str:
        if self.formatted:
            return self.formatted
        parts = [p for p in [self.street, self.city, self.state, self.postal_code, self.country] if p]
        return ", ".join(parts)

    def fingerprint(self) -> str:
        """Normalized key for deduplication."""
        return re.sub(r"\s+", " ", self.as_formatted().lower().strip())


@dataclass
class Organization:
    name: str = ""
    title: str = ""
    department: str = ""

    def to_dict(self) -> Dict:
        return {"name": self.name, "title": self.title, "department": self.department}

    @classmethod
    def from_dict(cls, d: Dict) -> "Organization":
        return cls(name=d.get("name", ""), title=d.get("title", ""), department=d.get("department", ""))


@dataclass
class SocialProfile:
    service: str = ""
    username: str = ""
    url: str = ""

    def to_dict(self) -> Dict:
        return {"service": self.service, "username": self.username, "url": self.url}

    @classmethod
    def from_dict(cls, d: Dict) -> "SocialProfile":
        return cls(service=d.get("service", ""), username=d.get("username", ""), url=d.get("url", ""))


@dataclass
class Contact:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    # Name fields
    first_name: str = ""
    last_name: str = ""
    middle_name: str = ""
    display_name: str = ""
    nickname: str = ""
    prefix: str = ""
    suffix: str = ""

    # Contact details
    emails: List[EmailAddress] = field(default_factory=list)
    phones: List[PhoneNumber] = field(default_factory=list)
    addresses: List[Address] = field(default_factory=list)
    organizations: List[Organization] = field(default_factory=list)
    social_profiles: List[SocialProfile] = field(default_factory=list)

    # Additional info
    notes: str = ""
    birthday: str = ""
    urls: List[str] = field(default_factory=list)
    photo: Optional[bytes] = None
    photo_type: str = ""

    # Metadata
    sources: List[str] = field(default_factory=list)

    # ------------------------------------------------------------------ #
    # Computed helpers
    # ------------------------------------------------------------------ #

    def full_name(self) -> str:
        if self.display_name:
            return self.display_name
        parts = [p for p in [self.prefix, self.first_name, self.middle_name, self.last_name, self.suffix] if p]
        return " ".join(parts)

    def sort_name(self) -> str:
        """Last, First for sorting."""
        if self.last_name:
            return f"{self.last_name}, {self.first_name}".strip(", ")
        return self.full_name()

    def email_values(self) -> List[str]:
        return [e.normalized() for e in self.emails]

    def phone_values(self) -> List[str]:
        return [p.normalized for p in self.phones if p.normalized]

    def primary_email(self) -> str:
        if not self.emails:
            return ""
        # Prefer work, then home, then first
        for t in ("work", "home"):
            for e in self.emails:
                if e.type.lower() == t:
                    return e.value
        return self.emails[0].value

    def primary_phone(self) -> str:
        if not self.phones:
            return ""
        for t in ("mobile", "cell", "home", "work"):
            for p in self.phones:
                if t in p.type.lower():
                    return p.value
        return self.phones[0].value

    def primary_org(self) -> str:
        if not self.organizations:
            return ""
        return self.organizations[0].name

    # ------------------------------------------------------------------ #
    # Serialisation
    # ------------------------------------------------------------------ #

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "middle_name": self.middle_name,
            "display_name": self.display_name,
            "nickname": self.nickname,
            "prefix": self.prefix,
            "suffix": self.suffix,
            "emails": [e.to_dict() for e in self.emails],
            "phones": [p.to_dict() for p in self.phones],
            "addresses": [a.to_dict() for a in self.addresses],
            "organizations": [o.to_dict() for o in self.organizations],
            "social_profiles": [s.to_dict() for s in self.social_profiles],
            "notes": self.notes,
            "birthday": self.birthday,
            "urls": self.urls,
            "photo": self.photo.hex() if self.photo else None,
            "photo_type": self.photo_type,
            "sources": self.sources,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "Contact":
        c = cls(
            id=d.get("id", str(uuid.uuid4())),
            first_name=d.get("first_name", ""),
            last_name=d.get("last_name", ""),
            middle_name=d.get("middle_name", ""),
            display_name=d.get("display_name", ""),
            nickname=d.get("nickname", ""),
            prefix=d.get("prefix", ""),
            suffix=d.get("suffix", ""),
            notes=d.get("notes", ""),
            birthday=d.get("birthday", ""),
            urls=d.get("urls", []),
            photo_type=d.get("photo_type", ""),
            sources=d.get("sources", []),
        )
        c.emails = [EmailAddress.from_dict(e) for e in d.get("emails", [])]
        c.phones = [PhoneNumber.from_dict(p) for p in d.get("phones", [])]
        c.addresses = [Address.from_dict(a) for a in d.get("addresses", [])]
        c.organizations = [Organization.from_dict(o) for o in d.get("organizations", [])]
        c.social_profiles = [SocialProfile.from_dict(s) for s in d.get("social_profiles", [])]
        if d.get("photo"):
            try:
                c.photo = bytes.fromhex(d["photo"])
            except (ValueError, TypeError):
                c.photo = None
        return c
