"""
Deduplication engine.

Uses a multi-signal scoring approach to find contacts that represent the same person:

  Signal                          | Score | Auto-merge threshold
  --------------------------------|-------|---------------------
  Shared email (exact, normalised)| 100   | yes (>= 80)
  Shared phone (E.164 normalised) |  85   | yes
  Name exact match                |  75   | yes
  Name fuzzy >= 95 %              |  65   | yes
  Name fuzzy >= 85 %              |  45   | review (50-79)
  Name fuzzy >= 75 %              |  25   | skip unless boosted
  Same org (bonus)                | +10   | boosts adjacent score

Contacts with score >= AUTO_MERGE_THRESHOLD are merged automatically.
Contacts with score in [REVIEW_THRESHOLD, AUTO_MERGE_THRESHOLD) are surfaced
for interactive review.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from contacts_app.models import Contact

AUTO_MERGE_THRESHOLD = 80
REVIEW_THRESHOLD = 50


@dataclass
class DuplicatePair:
    idx_a: int
    idx_b: int
    score: float
    reasons: List[str]


class UnionFind:
    """Path-compressed weighted union-find for grouping duplicate clusters."""

    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]  # path halving
            x = self.parent[x]
        return x

    def union(self, x: int, y: int) -> None:
        px, py = self.find(x), self.find(y)
        if px == py:
            return
        if self.rank[px] < self.rank[py]:
            px, py = py, px
        self.parent[py] = px
        if self.rank[px] == self.rank[py]:
            self.rank[px] += 1


def score_pair(a: Contact, b: Contact) -> Tuple[float, List[str]]:
    """
    Return (score, reasons) for how likely a and b are the same person.
    Score is 0–100; 100 = definitive match.
    """
    score = 0.0
    reasons: List[str] = []

    # ── Email exact match ─────────────────────────────────────────────
    emails_a: Set[str] = set(a.email_values())
    emails_b: Set[str] = set(b.email_values())
    shared_emails = emails_a & emails_b
    if shared_emails:
        return 100.0, [f"shared email: {next(iter(shared_emails))}"]

    # ── Phone match ───────────────────────────────────────────────────
    phones_a: Set[str] = {p for p in a.phone_values() if len(p) >= 7}
    phones_b: Set[str] = {p for p in b.phone_values() if len(p) >= 7}
    shared_phones = phones_a & phones_b
    if shared_phones:
        score = max(score, 85.0)
        reasons.append(f"shared phone: {next(iter(shared_phones))}")

    # ── Name similarity ───────────────────────────────────────────────
    name_a = a.full_name().strip()
    name_b = b.full_name().strip()

    if name_a and name_b:
        try:
            from rapidfuzz import fuzz

            # token_sort_ratio handles "John Smith" vs "Smith, John"
            ratio = fuzz.token_sort_ratio(name_a.lower(), name_b.lower())
        except ImportError:
            # Fallback: simple exact compare
            ratio = 100 if name_a.lower() == name_b.lower() else 0

        if ratio >= 98:
            score = max(score, 75.0)
            reasons.append(f"near-exact name match ({ratio:.0f}%)")
        elif ratio >= 90:
            score = max(score, 60.0)
            reasons.append(f"strong name similarity ({ratio:.0f}%)")
        elif ratio >= 82:
            score = max(score, 45.0)
            reasons.append(f"fuzzy name match ({ratio:.0f}%)")
        elif ratio >= 72:
            score = max(score, 25.0)
            reasons.append(f"weak name similarity ({ratio:.0f}%)")

        # Also try partial match for "Bob" vs "Robert" type abbreviations
        try:
            from rapidfuzz import fuzz

            partial = fuzz.partial_ratio(name_a.lower(), name_b.lower())
            if partial >= 95 and ratio < 90:
                score = max(score, 50.0)
                reasons.append(f"partial name match ({partial:.0f}%)")
        except ImportError:
            pass

    # ── Organisation bonus ────────────────────────────────────────────
    orgs_a = {o.name.lower().strip() for o in a.organizations if o.name.strip()}
    orgs_b = {o.name.lower().strip() for o in b.organizations if o.name.strip()}
    if orgs_a and orgs_b and (orgs_a & orgs_b):
        if score > 0:
            score += 10
            reasons.append(f"same org: {next(iter(orgs_a & orgs_b))}")

    return min(score, 100.0), reasons


def find_duplicates(
    contacts: List[Contact],
) -> Tuple[List[DuplicatePair], List[DuplicatePair]]:
    """
    Compare every pair and split into:
      auto_merge  – score >= AUTO_MERGE_THRESHOLD
      to_review   – REVIEW_THRESHOLD <= score < AUTO_MERGE_THRESHOLD

    Returns (auto_merge_pairs, review_pairs).
    O(n²) — acceptable for typical personal contact lists (< 10 k contacts).
    """
    n = len(contacts)
    auto_pairs: List[DuplicatePair] = []
    review_pairs: List[DuplicatePair] = []

    for i in range(n):
        for j in range(i + 1, n):
            score, reasons = score_pair(contacts[i], contacts[j])
            if score >= AUTO_MERGE_THRESHOLD:
                auto_pairs.append(DuplicatePair(i, j, score, reasons))
            elif score >= REVIEW_THRESHOLD:
                review_pairs.append(DuplicatePair(i, j, score, reasons))

    # Sort by score descending so highest-confidence pairs appear first
    auto_pairs.sort(key=lambda p: p.score, reverse=True)
    review_pairs.sort(key=lambda p: p.score, reverse=True)
    return auto_pairs, review_pairs


def cluster_contacts(
    contacts: List[Contact], pairs: List[DuplicatePair]
) -> List[List[int]]:
    """
    Given a flat list of duplicate pairs (already filtered by threshold),
    return a list of clusters — each cluster is a list of indices into `contacts`
    that should be merged together.

    Single-contact clusters (no duplicates) are not returned.
    """
    uf = UnionFind(len(contacts))
    for pair in pairs:
        uf.union(pair.idx_a, pair.idx_b)

    # Group by root
    groups: Dict[int, List[int]] = {}
    for i in range(len(contacts)):
        root = uf.find(i)
        groups.setdefault(root, []).append(i)

    return [g for g in groups.values() if len(g) > 1]


def deduplicate(
    contacts: List[Contact],
    auto_only: bool = False,
    review_callback=None,
) -> Tuple[List[Contact], int]:
    """
    Main entry point for deduplication.

    Args:
        contacts:         Full list of contacts to process.
        auto_only:        If True, only apply high-confidence auto-merges;
                          skip interactive review.
        review_callback:  Optional callable(pair, contact_a, contact_b) -> bool
                          that returns True to approve the merge.
                          If None, review-threshold pairs are skipped.

    Returns:
        (deduplicated_contact_list, number_of_merges_performed)
    """
    from contacts_app.merger import merge_contacts

    auto_pairs, review_pairs = find_duplicates(contacts)

    approved_pairs = list(auto_pairs)

    if not auto_only and review_callback is not None:
        for pair in review_pairs:
            if review_callback(pair, contacts[pair.idx_a], contacts[pair.idx_b]):
                approved_pairs.append(pair)

    if not approved_pairs:
        return contacts, 0

    clusters = cluster_contacts(contacts, approved_pairs)

    # Build a set of indices that have been merged (as non-primary)
    merged_indices: Set[int] = set()
    result_map: Dict[int, Contact] = {}  # primary_idx -> merged contact

    for cluster in clusters:
        primary = cluster[0]
        to_merge = [contacts[i] for i in cluster]
        merged = merge_contacts(to_merge)
        result_map[primary] = merged
        for idx in cluster[1:]:
            merged_indices.add(idx)

    final: List[Contact] = []
    merge_count = 0
    for i, contact in enumerate(contacts):
        if i in merged_indices:
            continue  # absorbed into another contact
        if i in result_map:
            final.append(result_map[i])
            merge_count += len([c for c in clusters if c[0] == i]) + 1
        else:
            final.append(contact)

    return final, merge_count
