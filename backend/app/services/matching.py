"""Finds the stored lookup row an imported name means, by fixed rules (the same as `matchName` in the frontend)."""

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Author, Ingredient, Measurement, Preparation

Lookup = Ingredient | Measurement | Preparation | Author


def name_key(name: str) -> str:
    """The name lower-cased and trimmed, without accents, hyphens as spaces, and its last word singular."""
    text = unicodedata.normalize("NFKD", name.strip().lower())
    word = "".join(c for c in text if not unicodedata.combining(c)).replace("-", " ")
    # Not a dictionary: just enough for a plural and its singular to meet ("glass" stays "glass").
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if re.search(r"(ch|sh|x|z|ss|o)es$", word):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def match[T: Lookup](db: Session, model: type[T], name: str) -> T | None:
    """The row named `name` ignoring case (the NOCASE column), else the oldest whose name_key is the same."""
    if exact := db.scalars(select(model).where(model.name == name.strip())).first():
        return exact
    key = name_key(name)
    # shortcut: scans the kind's names on each call; fine at a few thousand rows, preload them for bulk imports.
    return next((row for row in db.scalars(select(model).order_by(model.id)) if name_key(row.name) == key), None)
