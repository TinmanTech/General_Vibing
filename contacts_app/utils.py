"""
Shared utility functions.
"""
from __future__ import annotations

import re


def normalize_phone(raw: str) -> str:
    """
    Try to return an E.164 normalized phone number.
    Falls back to digits-only string if phonenumbers library fails.
    """
    if not raw:
        return ""
    try:
        import phonenumbers

        # Try US first, then international prefix
        for region in (None, "US"):
            try:
                parsed = phonenumbers.parse(raw, region)
                if phonenumbers.is_valid_number(parsed):
                    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
            except phonenumbers.NumberParseException:
                continue
    except ImportError:
        pass

    # Fallback: strip everything except digits and leading +
    digits = re.sub(r"[^\d+]", "", raw)
    return digits


def clean_type(type_str: str) -> str:
    """Normalize a TYPE string (e.g., 'WORK' -> 'work', 'pref,WORK' -> 'work')."""
    if not type_str:
        return "other"
    # Some vCards encode multiple types comma-separated
    types = [t.strip().lower() for t in re.split(r"[,;]", type_str)]
    # Drop 'pref' and 'internet' meta-types
    for skip in ("pref", "internet", "voice", "cell"):
        if skip in types:
            types.remove(skip)
    return types[0] if types else "other"
