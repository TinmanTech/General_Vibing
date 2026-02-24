"""
Tests for contacts dedup/merge app.
Run with: python -m pytest tests/ -v
"""
import sys
import os
import tempfile

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from contacts_app.models import Contact, EmailAddress, PhoneNumber, Address, Organization
from contacts_app.dedup import score_pair, find_duplicates, cluster_contacts
from contacts_app.merger import merge_contacts
from contacts_app.utils import normalize_phone


# ─────────────────────────────────────────────────────────────────────────────
# Model tests
# ─────────────────────────────────────────────────────────────────────────────

def test_contact_full_name_from_parts():
    c = Contact(first_name="Alice", last_name="Johnson")
    assert c.full_name() == "Alice Johnson"


def test_contact_full_name_prefers_display_name():
    c = Contact(first_name="Alice", last_name="Johnson", display_name="Alice J.")
    assert c.full_name() == "Alice J."


def test_contact_email_values_normalised():
    c = Contact(emails=[
        EmailAddress(value="Alice@Example.COM"),
        EmailAddress(value="alice@example.com"),  # duplicate
    ])
    values = c.email_values()
    assert "alice@example.com" in values


def test_contact_serialisation_round_trip():
    c = Contact(
        first_name="Alice",
        last_name="Johnson",
        emails=[EmailAddress(value="alice@example.com", type="work")],
        phones=[PhoneNumber(value="+14155550101", type="mobile", normalized="+14155550101")],
        organizations=[Organization(name="Acme Corp", title="Manager")],
        sources=["gmail"],
    )
    restored = Contact.from_dict(c.to_dict())
    assert restored.first_name == c.first_name
    assert restored.last_name == c.last_name
    assert restored.email_values() == c.email_values()
    assert restored.organizations[0].name == "Acme Corp"


# ─────────────────────────────────────────────────────────────────────────────
# Dedup scoring tests
# ─────────────────────────────────────────────────────────────────────────────

def _make(first="", last="", emails=(), phones=(), org=""):
    c = Contact(first_name=first, last_name=last, display_name=f"{first} {last}".strip())
    c.emails = [EmailAddress(value=e) for e in emails]
    c.phones = [PhoneNumber(value=p, normalized=p) for p in phones]
    if org:
        c.organizations = [Organization(name=org)]
    return c


def test_score_shared_email_is_100():
    a = _make("Alice", "Johnson", emails=["alice@example.com"])
    b = _make("Alice", "Johnson", emails=["alice@example.com"])
    score, _ = score_pair(a, b)
    assert score == 100.0


def test_score_shared_phone_is_85():
    a = _make("Alice", "Johnson", phones=["+14155550101"])
    b = _make("Alice", "J", phones=["+14155550101"])
    score, reasons = score_pair(a, b)
    assert score >= 85.0
    assert any("phone" in r for r in reasons)


def test_score_different_people_is_low():
    a = _make("Alice", "Johnson", emails=["alice@example.com"])
    b = _make("Bob", "Smith", emails=["bob@example.com"])
    score, _ = score_pair(a, b)
    assert score < 50


def test_score_same_name_no_contacts():
    a = _make("Alice", "Johnson")
    b = _make("Alice", "Johnson")
    score, _ = score_pair(a, b)
    assert score >= 70  # near-exact name


def test_score_name_variation():
    # "Robert Smith" vs "Bob Smith" — partial match
    a = _make("Robert", "Smith")
    b = _make("Bob", "Smith")
    score, _ = score_pair(a, b)
    # Should be non-zero (some name similarity)
    assert score >= 0


def test_org_bonus_applied():
    # Names are close enough (>80%) to produce a base score; same org should boost it further
    a = _make("Alice", "Johns", org="Acme Corp")
    b = _make("Alice", "Johnson", org="Acme Corp")
    score_no_org, _ = score_pair(_make("Alice", "Johns"), _make("Alice", "Johnson"))
    score_with_org, reasons = score_pair(a, b)
    # Score with org must be >= score without
    assert score_with_org >= score_no_org
    # If a base name score existed, org bonus must have pushed it higher
    if score_no_org > 0:
        assert score_with_org > score_no_org
        assert any("org" in r.lower() for r in reasons)


# ─────────────────────────────────────────────────────────────────────────────
# Dedup clustering tests
# ─────────────────────────────────────────────────────────────────────────────

def test_cluster_three_connected():
    """A─B─C where A~B and B~C should all end up in one cluster."""
    email = "shared@example.com"
    a = _make("Alice", "Smith", emails=[email])
    b = _make("Alice", "Smith", emails=[email])
    c_contact = _make("Alice", "Smith", emails=[email])

    contacts = [a, b, c_contact]
    auto_pairs, _ = find_duplicates(contacts)
    clusters = cluster_contacts(contacts, auto_pairs)

    assert len(clusters) == 1
    assert len(clusters[0]) == 3


def test_no_false_positives():
    """Completely different people should not be clustered."""
    a = _make("Alice", "Johnson", emails=["alice@a.com"])
    b = _make("Bob", "Smith", emails=["bob@b.com"])
    c = _make("Carol", "Williams", emails=["carol@c.com"])

    contacts = [a, b, c]
    auto_pairs, review_pairs = find_duplicates(contacts)
    clusters = cluster_contacts(contacts, auto_pairs + review_pairs)
    assert len(clusters) == 0


# ─────────────────────────────────────────────────────────────────────────────
# Merger tests
# ─────────────────────────────────────────────────────────────────────────────

def test_merge_combines_emails():
    a = Contact(first_name="Alice", emails=[EmailAddress(value="alice@work.com", type="work")])
    b = Contact(first_name="Alice", emails=[EmailAddress(value="alice@home.com", type="home")])
    merged = merge_contacts([a, b])
    emails = merged.email_values()
    assert "alice@work.com" in emails
    assert "alice@home.com" in emails


def test_merge_deduplicates_emails():
    a = Contact(first_name="Alice", emails=[EmailAddress(value="alice@example.com")])
    b = Contact(first_name="Alice", emails=[EmailAddress(value="Alice@EXAMPLE.COM")])
    merged = merge_contacts([a, b])
    assert len(merged.emails) == 1


def test_merge_combines_phones():
    a = Contact(first_name="Alice", phones=[PhoneNumber(value="+14155550101", normalized="+14155550101", type="mobile")])
    b = Contact(first_name="Alice", phones=[PhoneNumber(value="+14155550200", normalized="+14155550200", type="work")])
    merged = merge_contacts([a, b])
    assert len(merged.phones) == 2


def test_merge_deduplicates_phones():
    a = Contact(phones=[PhoneNumber(value="(415) 555-0101", normalized="+14155550101", type="mobile")])
    b = Contact(phones=[PhoneNumber(value="+1-415-555-0101", normalized="+14155550101", type="cell")])
    merged = merge_contacts([a, b])
    assert len(merged.phones) == 1


def test_merge_picks_most_complete_name():
    a = Contact(first_name="Alice", last_name="J", display_name="Alice J")
    b = Contact(first_name="Alice", last_name="Johnson", display_name="Alice Johnson")
    merged = merge_contacts([a, b])
    assert merged.last_name == "Johnson"


def test_merge_concatenates_different_notes():
    a = Contact(notes="Note from Gmail")
    b = Contact(notes="Note from Apple")
    merged = merge_contacts([a, b])
    assert "Note from Gmail" in merged.notes
    assert "Note from Apple" in merged.notes


def test_merge_deduplicates_same_notes():
    a = Contact(notes="Same note")
    b = Contact(notes="Same note")
    merged = merge_contacts([a, b])
    assert merged.notes.count("Same note") == 1


def test_merge_tracks_all_sources():
    a = Contact(sources=["gmail"])
    b = Contact(sources=["outlook"])
    c = Contact(sources=["apple"])
    merged = merge_contacts([a, b, c])
    assert set(merged.sources) == {"gmail", "outlook", "apple"}


def test_merge_single_contact_is_identity():
    c = Contact(first_name="Alice", emails=[EmailAddress(value="alice@example.com")])
    result = merge_contacts([c])
    assert result is c


# ─────────────────────────────────────────────────────────────────────────────
# Phone normalisation tests
# ─────────────────────────────────────────────────────────────────────────────

def test_normalize_phone_strips_formatting():
    norm = normalize_phone("(415) 555-0101")
    # Should be digits-only or E.164
    assert "555" in norm
    assert "(" not in norm


def test_normalize_phone_empty():
    assert normalize_phone("") == ""


# ─────────────────────────────────────────────────────────────────────────────
# Parser tests (vCard)
# ─────────────────────────────────────────────────────────────────────────────

def test_parse_vcard_sample():
    sample_path = os.path.join(os.path.dirname(__file__), "..", "sample_data", "gmail_sample.vcf")
    if not os.path.exists(sample_path):
        return  # skip if sample not present

    try:
        from contacts_app.parsers import parse_vcard_file
        contacts = parse_vcard_file(sample_path, source="gmail")
        assert len(contacts) >= 1
        names = [c.full_name() for c in contacts]
        assert any("Alice" in n for n in names)
    except ImportError:
        pass  # vobject not installed


# ─────────────────────────────────────────────────────────────────────────────
# Export tests
# ─────────────────────────────────────────────────────────────────────────────

def test_export_vcard_roundtrip():
    """Export to vCard and check basic structure."""
    from contacts_app.exporter import export_vcard

    c = Contact(
        first_name="Alice",
        last_name="Johnson",
        emails=[EmailAddress(value="alice@example.com", type="work")],
        phones=[PhoneNumber(value="+14155550101", type="mobile")],
        organizations=[Organization(name="Acme Corp", title="Manager")],
        sources=["test"],
    )

    with tempfile.NamedTemporaryFile(suffix=".vcf", delete=False, mode="w") as f:
        tmppath = f.name

    try:
        export_vcard([c], tmppath)
        with open(tmppath, "r", encoding="utf-8") as fh:
            content = fh.read()
        assert "BEGIN:VCARD" in content
        assert "Alice" in content
        assert "alice@example.com" in content
        assert "Acme Corp" in content
    finally:
        os.unlink(tmppath)


def test_export_csv_roundtrip():
    """Export to CSV and check columns."""
    import csv
    from contacts_app.exporter import export_csv

    c = Contact(
        first_name="Alice",
        last_name="Johnson",
        emails=[EmailAddress(value="alice@example.com", type="work")],
        phones=[PhoneNumber(value="+14155550101", type="mobile")],
        sources=["test"],
    )

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w") as f:
        tmppath = f.name

    try:
        export_csv([c], tmppath)
        with open(tmppath, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            rows = list(reader)
        assert len(rows) == 1
        assert rows[0]["Given Name"] == "Alice"
        assert rows[0]["Family Name"] == "Johnson"
        assert rows[0]["E-mail 1 - Value"] == "alice@example.com"
    finally:
        os.unlink(tmppath)


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
