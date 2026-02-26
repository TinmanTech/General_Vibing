"""
CLI entry point for the contacts dedup/merge tool.

Commands
--------
  contacts import <file> [--source gmail|outlook|apple|auto]
  contacts list [--search QUERY] [--limit N]
  contacts show <id-or-name>
  contacts dedup [--auto] [--dry-run]
  contacts export <output-file> [--format vcard|csv]
  contacts stats
  contacts history
  contacts clear [--yes]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional

import click

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich import box
    from rich.prompt import Confirm
    from rich.text import Text

    console = Console()
    _RICH = True
except ImportError:
    _RICH = False
    console = None  # type: ignore

from contacts_app.models import Contact
from contacts_app.storage import ContactDatabase


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _print(msg: str, style: str = "") -> None:
    if _RICH:
        console.print(msg, style=style)
    else:
        print(msg)


def _error(msg: str) -> None:
    _print(f"[bold red]Error:[/bold red] {msg}" if _RICH else f"Error: {msg}", style="")


def _success(msg: str) -> None:
    _print(f"[bold green]{msg}[/bold green]" if _RICH else msg)


def _detect_source(filepath: str) -> str:
    """Guess source from filename / extension."""
    name = Path(filepath).name.lower()
    if "gmail" in name or "google" in name:
        return "gmail"
    if "outlook" in name or "office365" in name:
        return "outlook"
    if "apple" in name or "icloud" in name or "iphone" in name:
        return "apple"
    ext = Path(filepath).suffix.lower()
    if ext == ".vcf":
        return "vcard"
    if ext == ".csv":
        # Try to detect by header
        try:
            with open(filepath, "r", encoding="utf-8-sig") as fh:
                header = fh.readline().lower()
            if "given name" in header or "e-mail 1" in header:
                return "gmail"
            if "first name" in header and "e-mail address" in header:
                return "outlook"
        except Exception:
            pass
        return "csv"
    return "unknown"


def _load_file(filepath: str, source: str) -> List[Contact]:
    """Parse a file and return contacts."""
    ext = Path(filepath).suffix.lower()

    if ext == ".vcf":
        from contacts_app.parsers import parse_vcard_file
        return parse_vcard_file(filepath, source=source)

    if ext == ".csv":
        if source in ("gmail", "google"):
            from contacts_app.parsers import parse_google_csv
            return parse_google_csv(filepath, source=source)
        elif source in ("outlook", "office365"):
            from contacts_app.parsers import parse_outlook_csv
            return parse_outlook_csv(filepath, source=source)
        else:
            # Try Google CSV first (more columns), fall back to Outlook
            try:
                from contacts_app.parsers import parse_google_csv
                contacts = parse_google_csv(filepath, source=source)
                if contacts:
                    return contacts
            except Exception:
                pass
            from contacts_app.parsers import parse_outlook_csv
            return parse_outlook_csv(filepath, source=source)

    raise ValueError(f"Unsupported file format: {ext}. Use .vcf or .csv")


def _render_contact(c: Contact) -> None:
    """Pretty-print a single contact card."""
    if not _RICH:
        _print(f"\n--- {c.full_name()} ---")
        if c.emails:
            for e in c.emails:
                _print(f"  Email ({e.type}): {e.value}")
        if c.phones:
            for p in c.phones:
                _print(f"  Phone ({p.type}): {p.value}")
        if c.organizations:
            for o in c.organizations:
                line = o.name
                if o.title:
                    line += f" / {o.title}"
                _print(f"  Org: {line}")
        if c.birthday:
            _print(f"  Birthday: {c.birthday}")
        if c.notes:
            _print(f"  Notes: {c.notes[:120]}")
        if c.sources:
            _print(f"  Sources: {', '.join(c.sources)}")
        return

    table = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    table.add_column("Field", style="bold cyan", width=14)
    table.add_column("Value")

    table.add_row("Name", c.full_name() or "[dim]Unknown[/dim]")
    if c.nickname:
        table.add_row("Nickname", c.nickname)

    for e in c.emails:
        table.add_row(f"Email ({e.type})", e.value)
    for p in c.phones:
        table.add_row(f"Phone ({p.type})", p.value)
    for o in c.organizations:
        val = o.name
        if o.title:
            val += f" · {o.title}"
        if o.department:
            val += f" · {o.department}"
        table.add_row("Org", val)
    for a in c.addresses:
        table.add_row(f"Address ({a.type})", a.as_formatted() or a.formatted)
    for url in c.urls:
        table.add_row("URL", url)
    for sp in c.social_profiles:
        label = sp.service or "Social"
        table.add_row(label.title(), sp.username or sp.url)
    if c.birthday:
        table.add_row("Birthday", c.birthday)
    if c.notes:
        table.add_row("Notes", c.notes[:200] + ("…" if len(c.notes) > 200 else ""))
    if c.sources:
        table.add_row("Sources", ", ".join(c.sources))
    table.add_row("ID", f"[dim]{c.id}[/dim]")

    console.print(Panel(table, title=f"[bold]{c.full_name() or 'Unknown'}[/bold]", expand=False))


# ─────────────────────────────────────────────────────────────────────────────
# CLI group
# ─────────────────────────────────────────────────────────────────────────────


@click.group()
@click.option("--db", default=None, help="Path to contacts database (default: ~/.contacts_master.db)")
@click.pass_context
def cli(ctx, db):
    """Contacts dedup & merge tool — import from Gmail, Outlook, Apple."""
    ctx.ensure_object(dict)
    ctx.obj["db"] = ContactDatabase(db_path=db)


# ─────────────────────────────────────────────────────────────────────────────
# import
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("import")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True))
@click.option(
    "--source", "-s",
    default="auto",
    type=click.Choice(["auto", "gmail", "google", "outlook", "apple", "vcard"], case_sensitive=False),
    show_default=True,
    help="Source system (auto-detects by filename/header if omitted).",
)
@click.option("--no-dedup", is_flag=True, default=False, help="Skip deduplication after import.")
@click.pass_context
def cmd_import(ctx, files, source, no_dedup):
    """Import contacts from one or more .vcf or .csv files."""
    db: ContactDatabase = ctx.obj["db"]
    total_new = 0

    for filepath in files:
        actual_source = source if source != "auto" else _detect_source(filepath)
        _print(f"Importing [bold]{filepath}[/bold] (source: {actual_source})…" if _RICH else f"Importing {filepath} (source: {actual_source})...")

        try:
            contacts = _load_file(filepath, actual_source)
        except Exception as exc:
            _error(str(exc))
            continue

        if not contacts:
            _print("  No contacts found in file.")
            continue

        # Filter out completely empty contacts
        contacts = [c for c in contacts if c.full_name().strip() or c.emails or c.phones]

        db.upsert_many(contacts)
        db.log_import(actual_source, str(filepath), len(contacts))
        _success(f"  Imported {len(contacts)} contacts from {Path(filepath).name}")
        total_new += len(contacts)

    _print(f"\nTotal imported: {total_new}. Database now has {db.count()} contacts.")

    if not no_dedup and total_new > 0:
        _print("\nRunning automatic deduplication…" if _RICH else "\nRunning automatic deduplication...")
        ctx.invoke(cmd_dedup, auto=True, dry_run=False)


# ─────────────────────────────────────────────────────────────────────────────
# list
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("list")
@click.option("--search", "-q", default="", help="Search by name, email, or phone.")
@click.option("--limit", "-n", default=50, show_default=True, help="Max contacts to display.")
@click.pass_context
def cmd_list(ctx, search, limit):
    """List contacts in the database."""
    db: ContactDatabase = ctx.obj["db"]
    contacts = db.search(search) if search else db.all()

    if not contacts:
        _print("No contacts found." + (f" (query: {search!r})" if search else ""))
        return

    if not _RICH:
        for c in contacts[:limit]:
            print(f"{c.sort_name():<30}  {c.primary_email():<35}  {c.primary_phone():<18}  {c.primary_org()}")
        if len(contacts) > limit:
            print(f"… and {len(contacts)-limit} more (use --limit)")
        return

    table = Table(title=f"Contacts ({len(contacts)} total)", box=box.ROUNDED)
    table.add_column("Name", style="bold", min_width=20)
    table.add_column("Email", min_width=28)
    table.add_column("Phone", min_width=16)
    table.add_column("Company", min_width=16)
    table.add_column("Sources", style="dim")

    for c in contacts[:limit]:
        table.add_row(
            c.sort_name() or "[dim]Unknown[/dim]",
            c.primary_email() or "",
            c.primary_phone() or "",
            c.primary_org() or "",
            ", ".join(c.sources),
        )

    if len(contacts) > limit:
        table.caption = f"Showing {limit} of {len(contacts)} — use --limit to see more"

    console.print(table)


# ─────────────────────────────────────────────────────────────────────────────
# show
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("show")
@click.argument("query")
@click.pass_context
def cmd_show(ctx, query):
    """Show detailed info for a contact (search by name, email, or ID)."""
    db: ContactDatabase = ctx.obj["db"]

    # Try exact ID first
    contact = db.get(query)
    if contact:
        _render_contact(contact)
        return

    # Search
    results = db.search(query)
    if not results:
        _print(f"No contacts found for {query!r}.")
        return
    if len(results) == 1:
        _render_contact(results[0])
        return

    _print(f"Found {len(results)} matches for {query!r}:\n")
    for i, c in enumerate(results[:10]):
        _print(f"  [{i+1}] {c.full_name()}  {c.primary_email()}")

    try:
        idx = int(click.prompt("\nSelect number", default="1")) - 1
        _render_contact(results[idx])
    except (ValueError, IndexError):
        _error("Invalid selection.")


# ─────────────────────────────────────────────────────────────────────────────
# dedup
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("dedup")
@click.option("--auto", "-a", is_flag=True, default=False, help="Auto-merge all high-confidence duplicates without prompting.")
@click.option("--dry-run", is_flag=True, default=False, help="Show what would be merged without changing anything.")
@click.pass_context
def cmd_dedup(ctx, auto, dry_run):
    """Find and merge duplicate contacts."""
    from contacts_app.dedup import find_duplicates, cluster_contacts, AUTO_MERGE_THRESHOLD, REVIEW_THRESHOLD
    from contacts_app.merger import merge_contacts

    db: ContactDatabase = ctx.obj["db"]
    contacts = db.all()

    if not contacts:
        _print("Database is empty. Import some contacts first.")
        return

    _print(f"Scanning {len(contacts)} contacts for duplicates…")

    auto_pairs, review_pairs = find_duplicates(contacts)

    if not auto_pairs and not review_pairs:
        _success("No duplicates found! Your contacts are already clean.")
        return

    _print(f"\nFound [bold]{len(auto_pairs)}[/bold] high-confidence duplicate pairs (score >= {AUTO_MERGE_THRESHOLD})")
    if review_pairs:
        _print(f"Found [bold]{len(review_pairs)}[/bold] possible duplicate pairs (score {REVIEW_THRESHOLD}–{AUTO_MERGE_THRESHOLD-1})")

    # ── Auto-merge cluster ─────────────────────────────────────────────
    approved_pairs = list(auto_pairs)

    if not auto and not dry_run and review_pairs:
        _print(f"\n[bold yellow]Review mode[/bold yellow] — {len(review_pairs)} possible duplicates to review\n")
        for pair in review_pairs:
            ca = contacts[pair.idx_a]
            cb = contacts[pair.idx_b]

            if _RICH:
                console.rule(f"Score: {pair.score:.0f}  |  {', '.join(pair.reasons)}")
                _render_contact(ca)
                _render_contact(cb)
                merge_it = Confirm.ask("Merge these two contacts?", default=False)
            else:
                print(f"\n--- Score {pair.score:.0f}: {', '.join(pair.reasons)} ---")
                print(f"  A: {ca.full_name()}  {ca.primary_email()}  {ca.primary_phone()}")
                print(f"  B: {cb.full_name()}  {cb.primary_email()}  {cb.primary_phone()}")
                merge_it = input("Merge? [y/N]: ").strip().lower() == "y"

            if merge_it:
                approved_pairs.append(pair)

    # ── Build clusters and merge ───────────────────────────────────────
    clusters = cluster_contacts(contacts, approved_pairs)

    if not clusters:
        _print("No merges performed.")
        return

    total_contacts_merged = sum(len(cl) for cl in clusters)
    total_cards_saved = total_contacts_merged - len(clusters)

    _print(f"\n[bold]{len(clusters)}[/bold] merge group(s) — {total_cards_saved} duplicate card(s) will be removed")

    if dry_run:
        _print("\n[yellow]Dry run — no changes saved.[/yellow]")
        for cl in clusters:
            names = [contacts[i].full_name() for i in cl]
            _print(f"  Would merge: {' + '.join(repr(n) for n in names)}")
        return

    # Perform merges
    import uuid
    from typing import Set, Dict

    merged_indices: Set[int] = set()
    result_map: Dict[int, Contact] = {}

    for cluster in clusters:
        primary = cluster[0]
        to_merge = [contacts[i] for i in cluster]
        merged = merge_contacts(to_merge)
        result_map[primary] = merged
        for idx in cluster[1:]:
            merged_indices.add(idx)

    final: List[Contact] = []
    for i, contact in enumerate(contacts):
        if i in merged_indices:
            continue
        if i in result_map:
            final.append(result_map[i])
        else:
            final.append(contact)

    db.replace_all(final)
    _success(f"\nMerged {total_contacts_merged} contacts into {len(clusters)} → saved {total_cards_saved} duplicates.")
    _print(f"Database now has {db.count()} contacts.")


# ─────────────────────────────────────────────────────────────────────────────
# export
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("export")
@click.argument("output")
@click.option(
    "--format", "-f",
    "fmt",
    default="auto",
    type=click.Choice(["auto", "vcard", "csv"], case_sensitive=False),
    show_default=True,
    help="Output format (auto-detects from extension).",
)
@click.option("--search", "-q", default="", help="Export only contacts matching this query.")
@click.pass_context
def cmd_export(ctx, output, fmt, search):
    """Export the master contact list to a file."""
    from contacts_app.exporter import export_vcard, export_csv

    db: ContactDatabase = ctx.obj["db"]
    contacts = db.search(search) if search else db.all()

    if not contacts:
        _print("No contacts to export.")
        return

    if fmt == "auto":
        ext = Path(output).suffix.lower()
        fmt = "csv" if ext == ".csv" else "vcard"

    if fmt == "vcard":
        export_vcard(contacts, output)
    else:
        export_csv(contacts, output)

    _success(f"Exported {len(contacts)} contacts to {output} ({fmt})")


# ─────────────────────────────────────────────────────────────────────────────
# stats
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("stats")
@click.pass_context
def cmd_stats(ctx):
    """Show statistics about the contact database."""
    db: ContactDatabase = ctx.obj["db"]
    contacts = db.all()

    total = len(contacts)
    with_email = sum(1 for c in contacts if c.emails)
    with_phone = sum(1 for c in contacts if c.phones)
    with_photo = sum(1 for c in contacts if c.photo)
    with_org = sum(1 for c in contacts if c.organizations)
    multi_source = sum(1 for c in contacts if len(c.sources) > 1)

    # Source breakdown
    from collections import Counter
    source_counts: Counter = Counter()
    for c in contacts:
        for s in c.sources:
            source_counts[s] += 1

    if _RICH:
        table = Table(title="Contact Database Stats", box=box.ROUNDED)
        table.add_column("Metric", style="bold cyan")
        table.add_column("Value", justify="right")

        table.add_row("Total contacts", str(total))
        table.add_row("With email", str(with_email))
        table.add_row("With phone", str(with_phone))
        table.add_row("With photo", str(with_photo))
        table.add_row("With organization", str(with_org))
        table.add_row("Merged (multi-source)", str(multi_source))

        if source_counts:
            table.add_section()
            for src, count in source_counts.most_common():
                table.add_row(f"  From {src}", str(count))

        console.print(table)
    else:
        print(f"Total contacts:       {total}")
        print(f"With email:           {with_email}")
        print(f"With phone:           {with_phone}")
        print(f"With photo:           {with_photo}")
        print(f"With organization:    {with_org}")
        print(f"Merged (multi-source):{multi_source}")
        for src, count in source_counts.most_common():
            print(f"  From {src}: {count}")


# ─────────────────────────────────────────────────────────────────────────────
# history
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("history")
@click.pass_context
def cmd_history(ctx):
    """Show import history."""
    db: ContactDatabase = ctx.obj["db"]
    history = db.import_history()

    if not history:
        _print("No imports recorded yet.")
        return

    if _RICH:
        table = Table(title="Import History", box=box.ROUNDED)
        table.add_column("Date", style="dim")
        table.add_column("Source")
        table.add_column("File")
        table.add_column("Count", justify="right")

        for row in history:
            table.add_row(row["imported_at"], row["source"], Path(row["filename"]).name, str(row["count"]))
        console.print(table)
    else:
        for row in history:
            print(f"{row['imported_at']}  {row['source']:<12}  {Path(row['filename']).name:<30}  {row['count']}")


# ─────────────────────────────────────────────────────────────────────────────
# clear
# ─────────────────────────────────────────────────────────────────────────────


@cli.command("clear")
@click.option("--yes", is_flag=True, default=False, help="Skip confirmation prompt.")
@click.pass_context
def cmd_clear(ctx, yes):
    """Delete all contacts from the database."""
    db: ContactDatabase = ctx.obj["db"]
    if not yes:
        if _RICH:
            confirmed = Confirm.ask(f"[red]Delete all {db.count()} contacts?[/red]", default=False)
        else:
            confirmed = input(f"Delete all {db.count()} contacts? [y/N]: ").strip().lower() == "y"
        if not confirmed:
            _print("Aborted.")
            return
    db.clear()
    _success("All contacts deleted.")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────


def main():
    cli(obj={})


if __name__ == "__main__":
    main()
