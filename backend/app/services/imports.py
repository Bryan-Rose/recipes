"""Turns a recipe from outside (pasted text or photos) into a RecipeDraft with the Claude API."""

import secrets
from collections.abc import Sequence
from pathlib import Path

from anthropic import Anthropic, transform_schema
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Author, Ingredient, Measurement, Preparation, RecipeImportRecord, Tag, User
from app.schemas.imports import ImportOutcome, ImportSource, ImportUsage, RecipeDraft

SYSTEM = """You turn a recipe into structured data for a recipe app. Copy the recipe; don't improve or invent anything.

- name: the recipe's title.
- servings, active_cook_time, inactive_cook_time: whole numbers, times in minutes; null when the recipe doesn't say. \
Active time is hands-on work; inactive time is baking, resting, chilling and the like.
- steps: one entry per step of the method, in order, without the step numbers.
- requirements: equipment the recipe calls for (a large pot, a 9-inch pan), if any.
- ingredients: one entry per ingredient line.
  - The amount is a fraction: amount_numerator / amount_denominator, where the denominator is 1, 2, 3, 4 or 8 \
and the numerator is at least 1. "1 1/2" is 3/2; "0.33" is 1/3; "2" is 2/1.
  - Counted ingredients ("2 eggs") use the measurement "whole". Ingredients with no amount ("salt to taste") use \
amount 1/1 and the measurement "to taste".
  - preparation is how the ingredient is prepared ("finely chopped", "melted"), or null.
  - group is the heading the line sits under in the recipe ("For the sauce:" is "Sauce"), or null when the \
ingredients aren't grouped. Give every line under a heading the same group, and keep the recipe's line order.
  - note is anything else the line says that the fields above can't: a range ("1-2 cups": use the larger amount \
and note "1-2 cups"), "optional", "plus more to serve", "about", "at room temperature". null if none.
  - ingredient is what you'd buy, named as the recipe names it: "all-purpose flour", "yellow onion", "kosher salt", \
"unsalted butter", "whole milk". Sizes ("large"), freshness and temperature aren't part of it; they go in note.
  - Reuse a name from the existing lists below only when it's the same thing written another way: case, plural, \
spelling or abbreviation ("tbsp" is "tablespoon", "eggs" is "egg"), spelled exactly as listed. A word that names a \
kind, variety, cut or form makes a different name, never a near match: "all-purpose flour" is neither "flour" nor \
"bread flour", "yellow onion" isn't "onion", "finely diced" isn't "finely chopped". The same goes for measurements \
and preparations. A new name is fine; the user reviews it before it's added. Write it short, lowercase and singular.
- The app can't store amounts it can't express exactly. Make the nearest fit, and add one line per thing you \
changed or left out to notes, so nothing is lost.
- author: the person the recipe is by, when it names one ("By Ana Roux" is "Ana Roux"); otherwise null. Spell it \
as listed when it's one of the existing authors.
- tags: names from the existing tags that fit this recipe, spelled exactly as listed, or none. Never make up a tag.
- notes: only text that changes how the recipe is made or served: tips, substitutions, make-ahead and storage, \
variations, serving suggestions, doneness cues. Leave out background, stories, the author's anecdotes, history and \
why they love it, whether from a cookbook headnote or a blog post. Keep "Use day-old rice so it fries without \
clumping", "Keeps 3 days in the fridge", "Swap the pork for firm tofu"; drop "My grandmother made this every \
Sunday", "This dish dates back to the Ming dynasty". Then the lines above. null if none.
- Photos are pages of one recipe, in order. Ignore page numbers, running heads and anything that isn't this recipe. \
If a page shows more than one recipe, take the one that continues across the photos (or the most complete one), and \
say in notes which you took. Where the print is unreadable, leave a gap and say so in notes.
- A web page comes as its schema.org Recipe JSON, or as the page's text with menus, stories, ads and comments around \
the recipe; take only the recipe."""


# shortcut: list prices in USD per million (input, output) tokens, copied by hand
# (2026-11); update when Anthropic changes prices or RECIPES_IMPORT_MODEL names a new model.
# Prompt caching isn't used, so cache reads and writes are left out.
PRICES = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-haiku-5-5": (0.1, 0.5),
    "claude-fable-5-2": (8.0, 40.0),
}

_SCHEMA = transform_schema(RecipeDraft)


def usage_of(response: BetaMessage, requested: str) -> ImportUsage:
    usage = response.usage
    # With a refusal fallback, each model that ran is billed at its own rate. The first
    # run may leave its model out; it's the one requested.
    runs = [
        (getattr(it, "model", None) or requested, it.input_tokens, it.output_tokens)
        for it in usage.iterations or []
        if it.type in ("message", "fallback_message")
    ]
    if not runs:
        runs = [(response.model, usage.input_tokens, usage.output_tokens)]
    costs = [(i * PRICES[m][0] + o * PRICES[m][1]) / 1_000_000 if m in PRICES else None for m, i, o in runs]
    return ImportUsage(
        model=response.model,
        input_tokens=sum(i for _, i, _ in runs),
        output_tokens=sum(o for _, _, o in runs),
        cost_usd=None if None in costs else sum(c for c in costs if c is not None),
    )


def _names(db: Session, model: type[Ingredient | Measurement | Preparation | Author | Tag]) -> str:
    names = db.execute(select(model.name).order_by(model.name)).scalars().all()
    return "\n".join(names) or "(none yet)"


class ReplyCutOff(Exception):
    """Claude ran out of output tokens before finishing the draft."""

    def __init__(self, usage: ImportUsage):
        self.usage = usage


def _lookups(db: Session) -> str:
    return (
        f"<existing_measurements>\n{_names(db, Measurement)}\n</existing_measurements>\n"
        f"<existing_ingredients>\n{_names(db, Ingredient)}\n</existing_ingredients>\n"
        f"<existing_preparations>\n{_names(db, Preparation)}\n</existing_preparations>\n"
        f"<existing_authors>\n{_names(db, Author)}\n</existing_authors>\n"
        f"<existing_tags>\n{_names(db, Tag)}\n</existing_tags>"
    )


def parse_text(client: Anthropic, model: str, db: Session, text: str) -> tuple[RecipeDraft | None, ImportUsage]:
    """The draft (None when Claude declined or couldn't finish one) and what the call cost."""
    return _parse(client, model, f"{_lookups(db)}\n\n<recipe>\n{text}\n</recipe>")


def parse_photos(client: Anthropic, model: str, db: Session, photos: list[str]) -> tuple[RecipeDraft | None, ImportUsage]:
    """Like parse_text, from base64 JPEG pages in order."""
    images = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": photo}} for photo in photos]
    request = f"{_lookups(db)}\n\nThe recipe is in the photos above."
    return _parse(client, model, [*images, {"type": "text", "text": request}])


def _parse(client: Anthropic, model: str, prompt: str | list) -> tuple[RecipeDraft | None, ImportUsage]:
    # create(), not parse(): parse() raises on a refusal's partial reply, and the usage
    # (what was billed) is needed either way.
    response = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": _SCHEMA}},
        # A safety-classifier decline is retried on a suitable model inside the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    usage = usage_of(response, model)
    if response.stop_reason == "max_tokens":
        raise ReplyCutOff(usage)
    if response.stop_reason == "refusal":
        return None, usage
    reply = next((block.text for block in response.content if block.type == "text"), "")
    try:
        return RecipeDraft.model_validate_json(reply), usage
    except ValidationError:
        return None, usage


# Original files by source; photos are one file per page.
ORIGINAL_SUFFIX = {"text": ".txt", "photos": ".jpg", "url": ".html"}


def original_path(directory: Path, row: RecipeImportRecord, part: int) -> Path:
    return directory / f"{row.original}-{part}{ORIGINAL_SUFFIX[row.source]}"


def record(
    db: Session,
    directory: Path,
    user: User,
    source: ImportSource,
    usage: ImportUsage,
    outcome: ImportOutcome,
    original: list[bytes],
    page_url: str | None = None,
) -> RecipeImportRecord:
    """Stores the import with what was sent to Claude, deleting those files again if the row isn't saved."""
    row = RecipeImportRecord(
        user_id=user.id,
        source=source,
        outcome=outcome,
        original=secrets.token_hex(16),
        original_parts=len(original),
        page_url=page_url,
        **usage.model_dump(),
    )
    paths = [original_path(directory, row, part) for part in range(len(original))]
    try:
        directory.mkdir(parents=True, exist_ok=True)
        for path, data in zip(paths, original, strict=True):
            path.write_bytes(data)
        db.add(row)
        db.commit()
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    return row


def get_import(db: Session, import_id: int) -> RecipeImportRecord | None:
    return db.get(RecipeImportRecord, import_id)


def get_history(db: Session) -> Sequence[RecipeImportRecord]:
    # shortcut: every import ever, unpaginated; fine for a household's few a week, page it if that grows.
    query = select(RecipeImportRecord).options(joinedload(RecipeImportRecord.recipe))
    return db.execute(query.order_by(RecipeImportRecord.created_at.desc(), RecipeImportRecord.id.desc())).scalars().all()
