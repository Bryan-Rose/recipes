"""The plain text log of lookup changes. Nothing reads it back: it's for finding and undoing a mistake by hand."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Change:
    action: str  # merge, rename, not the same, not the same removed
    names: str
    recipes: int = 0


def write(path: Path, username: str, kind: str, changes: list[Change]) -> None:
    """Appends one tab-separated line per change. Call it after the commit: a failure is logged, never raised."""
    if not changes:
        return
    now = datetime.now(UTC).isoformat(timespec="seconds")
    fields = [(now, username, kind, change.action, change.names, f"{change.recipes} recipes") for change in changes]
    # A tab or newline inside a name would break the line up.
    lines = ["\t".join(" ".join(field.split()) for field in line) + "\n" for line in fields]
    try:
        with path.open("a", encoding="utf-8") as log:
            log.write("".join(lines))
    except OSError:
        logger.exception("Couldn't write the lookup log: %s", lines)
