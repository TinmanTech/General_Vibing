# Contacts Dedup & Merge

Import contacts from **Gmail**, **Outlook**, and **Apple** (iCloud/iPhone), automatically deduplicate them, merge duplicates losslessly, and export a single clean master list.

## Features

- **Multi-source import** — vCard (`.vcf`) from any provider; Google Contacts CSV; Outlook CSV
- **Smart deduplication** using multiple signals:
  - Exact email match → definitive duplicate
  - Normalized phone match (E.164) → high-confidence duplicate
  - Fuzzy name matching with `rapidfuzz` → catches "Bob Smith" vs "Robert Smith"
  - Organisation bonus — same company boosts borderline name matches
- **Lossless merge** — no information is ever dropped:
  - All emails, phones, and addresses are unioned and deduplicated
  - Best (most complete) name is kept
  - Notes are concatenated when they differ
  - Photo, birthday, URLs, social profiles all preserved
  - Sources tracked per contact (`gmail`, `outlook`, `apple`)
- **Interactive review** for medium-confidence pairs
- **SQLite** storage — persists your master list between sessions
- **Export** to vCard (re-import into Gmail / Apple / Outlook) or CSV
- **Rich terminal UI** with tables, panels, and colour

---

## Quick Start

### 1. Install

```bash
pip install -e .
# or without installing:
pip install -r requirements.txt
```

### 2. Export your contacts

| Source | How to export |
|--------|--------------|
| **Gmail** | contacts.google.com → Export → Google CSV **or** vCard |
| **Outlook** | People → Manage → Export contacts → CSV |
| **Apple / iCloud** | Contacts app → File → Export vCard (or icloud.com/contacts → select all → Export vCard) |

### 3. Import all files

```bash
contacts import google.vcf --source gmail
contacts import outlook_export.csv --source outlook
contacts import apple_contacts.vcf --source apple
```

Or import multiple files at once (source auto-detected from filename/header):

```bash
contacts import *.vcf *.csv
```

### 4. Deduplicate & merge

```bash
# Auto-merge high-confidence duplicates, prompt on borderline ones
contacts dedup

# Auto-merge everything without any prompts
contacts dedup --auto

# Preview what would be merged without changing anything
contacts dedup --dry-run
```

### 5. Export master list

```bash
# vCard — import back into Gmail, Apple, Outlook
contacts export master_contacts.vcf

# CSV — open in Excel or Google Sheets
contacts export master_contacts.csv
```

---

## All Commands

```
contacts import <file(s)> [--source auto|gmail|outlook|apple|vcard]
contacts list   [--search QUERY] [--limit N]
contacts show   <name-or-id>
contacts dedup  [--auto] [--dry-run]
contacts export <output> [--format auto|vcard|csv] [--search QUERY]
contacts stats
contacts history
contacts clear  [--yes]
```

### Global options

```
--db PATH    Use a custom database file (default: ~/.contacts_master.db)
```

---

## Deduplication Scoring

| Signal | Score | Action |
|--------|-------|--------|
| Shared email address (exact, normalised) | 100 | Auto-merge |
| Shared phone (E.164 normalised) | 85 | Auto-merge |
| Near-exact name (≥ 98% fuzzy ratio) | 75 | Auto-merge |
| Strong name similarity (≥ 90%) | 60 | Auto-merge |
| Moderate name similarity (≥ 82%) | 45 | Review prompt |
| Weak name similarity (≥ 72%) | 25 | Skipped |
| Same organisation **(bonus)** | +10 | Boosts adjacent score |

Auto-merge threshold: **80**
Review threshold: **50**

---

## File Format Notes

### Gmail / Google Contacts CSV
Export from [contacts.google.com](https://contacts.google.com) → **Export → Google CSV**.
Columns: `Given Name`, `Family Name`, `E-mail 1 - Value`, `Phone 1 - Value`, etc.

### Outlook CSV
Export from Outlook → **File → Open & Export → Import/Export → Export to a File → Comma Separated Values**.
Columns: `First Name`, `Last Name`, `E-mail Address`, `Mobile Phone`, `Company`, etc.

### Apple / iCloud vCard
- macOS: **Contacts app → File → Export → Export vCard**
- iCloud: [icloud.com/contacts](https://icloud.com/contacts) → Select All → Export vCard
- iPhone: Use the **Contacts+** app or AirDrop to export as `.vcf`

---

## Project Structure

```
contacts_app/
├── models.py          # Contact, EmailAddress, PhoneNumber, Address, etc.
├── storage.py         # SQLite database layer
├── dedup.py           # Multi-signal duplicate detection + union-find clustering
├── merger.py          # Lossless merge of contact groups
├── exporter.py        # vCard 3.0 and CSV export
├── utils.py           # Phone normalization, type cleaning
├── cli.py             # Click CLI with Rich terminal output
└── parsers/
    ├── vcard_parser.py  # vCard 2.1 / 3.0 / 4.0 (Gmail, Apple, Outlook vcf)
    ├── google_csv.py    # Google Contacts CSV format
    └── outlook_csv.py   # Outlook CSV format
```
