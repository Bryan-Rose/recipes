"""The Duplicates page: suggesting rows of a kind that look like the same thing, and merging or dismissing them."""

import re
from collections import defaultdict
from collections.abc import Iterable
from itertools import combinations
from typing import NamedTuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Preparation
from app.services import lookups
from app.services.lookup_log import Change
from app.services.lookup_use import NOT_DUPLICATES, Deduped, names_new_from, recipe_counts
from app.services.matching import ALIASES, name_key

# Why rows are suggested, in the order the groups are listed.
_WORD_ORDER, _LETTERS, _ENDING = range(3)

Pair = tuple[int, int]  # row ids, lower first


def _pair(a: int, b: int) -> Pair:
    return (a, b) if a < b else (b, a)


## Suggestions


def suggest(db: Session, model: type[Deduped], cookbook_id: int | None = None) -> list[list[dict]]:
    """Groups of rows that look like duplicates, likeliest first, each group's most used row first.

    With cookbook_id, only groups with a name new from that cookbook.
    """
    names: dict[int, str] = {row_id: name for row_id, name in db.execute(select(model.id, model.name))}
    counts = recipe_counts(db, model)
    pairs = NOT_DUPLICATES[model]
    dismissed: set[Pair] = {(low, high) for low, high in db.execute(select(pairs.low_id, pairs.high_id))}
    groups = _groups({row_id: name_key(name) for row_id, name in names.items()}, dismissed, endings=model is not Preparation)
    if cookbook_id is not None:
        new = names_new_from(db, model, cookbook_id)
        groups = [(hint, ids) for hint, ids in groups if new.intersection(ids)]

    def by_use(row_id: int) -> tuple[int, str]:
        return -counts.get(row_id, 0), names[row_id].lower()

    ordered = [(hint, sorted(ids, key=by_use)) for hint, ids in groups]
    ordered.sort(key=lambda group: (group[0], -sum(counts.get(row_id, 0) for row_id in group[1]), names[group[1][0]].lower(), group[1]))
    return [[{"id": row_id, "name": names[row_id], "recipe_count": counts.get(row_id, 0)} for row_id in ids] for _, ids in ordered]


def _groups(keys: dict[int, str], dismissed: set[Pair], *, endings: bool) -> list[tuple[int, list[int]]]:
    close = {pair: _LETTERS for pair in _letters_apart(keys)}
    close.update((pair, _WORD_ORDER) for pair in _same_words(keys))
    close = {pair: hint for pair, hint in close.items() if pair not in dismissed and _same_numbers(keys, pair)}

    groups: list[tuple[int, list[int]]] = []
    together: set[Pair] = set()
    for ids in _joined(close):
        inside = set(combinations(sorted(ids), 2))
        linked = [pair for pair in inside if pair in close]
        if inside & dismissed:
            # A third name links two that were marked not the same: show the pairs that made the group instead.
            groups += [(close[pair], list(pair)) for pair in linked]
            together.update(linked)
        else:
            groups.append((min(close[pair] for pair in linked), ids))
            together |= inside
    if endings:
        groups += [(_ENDING, list(pair)) for pair in _name_endings(keys) - dismissed - together if _same_numbers(keys, pair)]
    return groups


def _same_numbers(keys: dict[int, str], pair: Pair) -> bool:
    """Whether the names have the same numbers: a "14.5-ounce can" is neither a "15.5-ounce can" nor a "can"."""
    a, b = (sorted(re.findall(r"\d+(?:[./]\d+)?", keys[row_id])) for row_id in pair)
    return a == b


def _joined(pairs: Iterable[Pair]) -> list[list[int]]:
    """The ids of the pairs, with pairs that share an id joined into one group (union-find)."""
    parent: dict[int, int] = {}

    def root(row_id: int) -> int:
        while (up := parent.setdefault(row_id, row_id)) != row_id:
            parent[row_id] = row_id = parent.setdefault(up, up)
        return row_id

    for a, b in pairs:
        parent[root(a)] = root(b)
    groups: defaultdict[int, list[int]] = defaultdict(list)
    for row_id in parent:
        groups[root(row_id)].append(row_id)
    return list(groups.values())


def _same_words(keys: dict[int, str]) -> set[Pair]:
    by_words: defaultdict[tuple[str, ...], list[int]] = defaultdict(list)
    for row_id, key in keys.items():
        # Each word singular: name_key does only the last one, which "onions, yellow" moves.
        if words := tuple(sorted(name_key(word) for word in re.findall(r"\w+", key))):
            by_words[words].append(row_id)
    return {_pair(a, b) for ids in by_words.values() for a, b in combinations(ids, 2)}


def _name_endings(keys: dict[int, str]) -> set[Pair]:
    """Each name with every shorter name it ends in: "russet potato" with "potato"."""
    by_key: defaultdict[str, list[int]] = defaultdict(list)
    for row_id, key in keys.items():
        by_key[key].append(row_id)
    found = set()
    for row_id, key in keys.items():
        words = key.split(" ")
        for start in range(1, len(words)):
            found.update(_pair(row_id, other) for other in by_key.get(" ".join(words[start:]), ()))
    return found


def _letters_apart(keys: dict[int, str]) -> set[Pair]:
    # shortcut: compares every pair of names; if opening the page gets slow, group by deletion keys instead (each key
    # with a letter dropped), which finds the same pairs without comparing them all.
    by_length: defaultdict[int, list[tuple[str, int]]] = defaultdict(list)
    for row_id, key in keys.items():
        by_length[len(key)].append((key, row_id))
    found = set()
    for length, shorter in by_length.items():
        limit = 0 if length <= 3 else 1 if length <= 6 else 2
        for (a, a_id), (b, b_id) in combinations(shorter, 2):
            if _within(a, b, limit):
                found.add(_pair(a_id, b_id))
        for extra in range(1, limit + 1):
            for b, b_id in by_length.get(length + extra, ()):
                found.update(_pair(a_id, b_id) for a, a_id in shorter if _within(a, b, limit))
    return found


def _within(a: str, b: str, limit: int) -> bool:
    """Whether changing, adding or removing at most `limit` letters turns a into b."""
    if a == b:
        return True
    if limit == 0:
        return False
    start = 0
    while start < len(a) and start < len(b) and a[start] == b[start]:
        start += 1
    a, b = a[start:], b[start:]
    # The first difference costs one letter: changed, dropped from a, or dropped from b.
    return _within(a[1:], b[1:], limit - 1) or _within(a[1:], b, limit - 1) or _within(a, b[1:], limit - 1)


## Merging and dismissing


class InvalidGroupError(Exception):
    """A group merge that contradicts itself; the message says how."""


class Merged(NamedTuple):
    kept: Deduped
    removed_ids: list[int]
    changes: list[Change]


def _mark(db: Session, model: type[Deduped], a: Deduped, b: Deduped) -> list[Change]:
    """Stores the two as not the same, without committing; nothing if they already were."""
    pairs = NOT_DUPLICATES[model]
    low, high = _pair(a.id, b.id)
    if db.scalar(select(pairs.id).where(pairs.low_id == low, pairs.high_id == high)):
        return []
    db.add(pairs(low_id=low, high_id=high))
    db.flush()
    return [Change("not the same", f"{a.name} / {b.name}")]


def mark_not_same(db: Session, model: type[Deduped], a: Deduped, b: Deduped) -> list[Change]:
    changes = _mark(db, model, a, b)
    db.commit()
    return changes


def unmark_not_same(db: Session, model: type[Deduped], a: Deduped, b: Deduped) -> list[Change]:
    """Lets the two be suggested together again; no change if they weren't marked."""
    pairs = NOT_DUPLICATES[model]
    low, high = _pair(a.id, b.id)
    changes = [Change("not the same removed", f"{a.name} / {b.name}")]
    found = db.execute(delete(pairs).where(pairs.low_id == low, pairs.high_id == high)).rowcount  # pyright: ignore[reportAttributeAccessIssue]
    db.commit()
    return changes if found else []


def merge_group[M: Deduped](db: Session, model: type[M], keep: M, keep_name: str | None, others: list[M], not_same: list[M]) -> Merged:
    """Merges a group's ticked rows (keep and others) into one, and marks its unticked rows not the same as that one.

    keep_name is what the user typed to keep, if it isn't simply keep's name. All of it happens in one transaction.
    """
    ticked, unticked = {row.id: row for row in (keep, *others)}, {row.id for row in not_same}
    if len(ticked) != len(others) + 1 or unticked & ticked.keys() or len(unticked) != len(not_same):
        raise InvalidGroupError("A row can be in the group only once")
    kept, rename, keep_old_name = keep, None, False
    if keep_name is not None:
        kept, rename, keep_old_name = _row_to_keep(db, model, keep, keep_name, ticked, unticked)

    changes, removed_ids = [], []
    for row in ticked.values():
        if row.id != kept.id:
            changes.append(lookups.merge_change(db, model, row, kept))
            removed_ids.append(row.id)
            lookups.merge_rows(db, model, row, kept)
    # After the merges, so a ticked "scallions" no longer holds the key that "scallion" needs as an alias.
    if rename is not None and rename != kept.name:
        changes.append(lookups.rename_change(db, model, kept, rename))
        old_name, kept.name = kept.name, rename
        db.flush()
        if keep_old_name:
            _keep_alias(db, model, kept, old_name)
    for row in not_same:
        changes += _mark(db, model, kept, row)
    db.commit()
    return Merged(kept, removed_ids, changes)


def _row_to_keep[M: Deduped](
    db: Session, model: type[M], keep: M, name: str, ticked: dict[int, M], unticked: set[int]
) -> tuple[M, str | None, bool]:
    """The row `name` means, what to rename it to (None: leave it), and whether its old name becomes an alias.

    Found as match() finds it: by exact name, then key, then alias. Among several, a row outside the group comes first,
    so a group row is never renamed to a name another row matches; then a ticked one.
    """
    exact, key = name.strip().lower(), name_key(name)
    rows = db.scalars(select(model).order_by(model.id)).all()

    def preferred(row: M) -> tuple[int, bool]:
        return (2 if row.id in unticked else 1 if row.id in ticked else 0), row.id != keep.id

    same = [row for row in rows if row.name.strip().lower() == exact] or [row for row in rows if name_key(row.name) == key]
    found, by_alias = min(same, key=preferred, default=None), False
    if found is None:
        alias = ALIASES[model]
        found = db.scalars(select(model).join(alias, alias.row_id == model.id).where(alias.key == key)).first()
        by_alias = found is not None

    if found is None:
        return keep, name, True
    if found.id in unticked:
        raise InvalidGroupError("The name to keep belongs to a row marked not the same")
    if found.id not in ticked:
        return found, None, False
    if by_alias:
        db.execute(delete(ALIASES[model]).where(ALIASES[model].key == key))
        db.expire(found, ["aliases"])
    return found, name, by_alias


def _keep_alias(db: Session, model: type, row: Deduped, name: str) -> None:
    """Adds the row's old name as an alias, unless it's too short or another row still matches it, as a merge does."""
    try:
        lookups.add_alias(db, model, row.id, name)
    except lookups.ShortAliasError, lookups.AliasConflictError:
        pass
    db.expire(row, ["aliases"])
