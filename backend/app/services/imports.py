"""Turns a recipe from outside (pasted text or photos) into a RecipeDraft with the Claude API."""

import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from anthropic import Anthropic, transform_schema
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Author, Ingredient, Measurement, Preparation, RecipeImportRecord, User
from app.schemas.imports import ImportOutcome, ImportSource, ImportUsage, MatchedIngredient, RecipeDraft
from app.services import fetch
from app.services.matching import match

SYSTEM = """You turn a recipe into structured data for a recipe app. Copy the recipe; don't improve or invent anything.

- name: the recipe's title.
- servings, active_cook_time, inactive_cook_time: whole numbers, times in minutes; null when the recipe doesn't say. \
For a range of servings ("4 to 6"), use the larger and put "Serves 4 to 6" in notes. Active time is hands-on work; inactive time is baking, resting, chilling and the like.
- steps: one entry per step of the method, in order, without the step numbers.
- requirements: equipment the recipe calls for (a large pot, a 9-inch pan), if any.
- ingredients: one entry per ingredient line.
  - The amount is a fraction: amount_numerator / amount_denominator, where the denominator is 1, 2, 3, 4 or 8 \
and the numerator is at least 1, often larger than the denominator. "1 1/2" is 3/2; "1 3/4" is 7/4; "2 1/8" is 17/8; \
"0.33" is 1/3; "2" is 2/1. All of these are exact.
  - Never add amounts up. A line with two ("1/4 cup plus 3 tablespoons oil, divided") becomes two entries of the same \
ingredient, 1/4 "cup" and 3/1 "tablespoon", each with the note "1/4 cup plus 3 tablespoons, divided". "Plus more" isn't \
an amount; it goes in note.
  - measurement is the unit as a full, lowercase, singular word, never an abbreviation: "tbsp" is "tablespoon", \
"tsp" is "teaspoon", "oz" is "ounce", "lb" is "pound", "g" is "gram". A capital "T" is "tablespoon" and a small \
"t" is "teaspoon", so check the letter's case in the original.
  - A count of pieces of an ingredient uses the piece as the measurement: "3 cloves garlic" is 3, "clove", \
"garlic"; "2 sprigs thyme" is 2, "sprig", "thyme". Whole items use "whole": "2 large eggs" is 2, "whole", "egg". \
Ingredients with no amount ("salt to taste") use amount 1/1 and the measurement "to taste". "A pinch of" is 1/1 and \
the measurement "pinch".
  - A can, jar, package or other container with a size keeps the size in the measurement, as a decimal number, a hyphen, \
the full unit and the container: "1 (14 1/2 oz) can diced tomatoes" is 1, "14.5-ounce can", "diced tomatoes"; \
"2 (15-ounce) cans chickpeas" is 2, "15-ounce can", "chickpeas". Never multiply the size by the count, and don't repeat \
the size in note. For a range of sizes use the larger and put the range in note: "1 (12- to 14-ounce) package silken \
tofu" is 1, "14-ounce package", "silken tofu", note "12- to 14-ounce". Without a size it's just "can".
  - The exception is one package or bag of fresh produce with its weight: use the weight as the amount, and put the \
package in note. "1 package romaine hearts (6 to 8 ounces), chopped" is 8, "ounce", "romaine heart", preparation \
"chopped", note "1 package, 6 to 8 ounces".
  - preparation is the one main step done to the ingredient, in the line's own words and as few of them as possible \
("finely chopped", "chopped", "melted"), or null. When the line says more (a second step, a choice, a size, a shape, \
what it's mixed with), keep the step that decides the final cut or state, and put the line's fuller wording in note: \
"peeled and chopped" is "chopped", note "peeled and chopped"; "halved lengthwise and thinly sliced into half moons" is \
"thinly sliced", note "halved lengthwise and thinly sliced into half moons"; "finely grated or pressed" is "finely \
grated", note "or pressed"; "beaten with 1 tablespoon water" is "beaten", note "with 1 tablespoon water". Never add a \
word such as "finely" or "thinly" that the line doesn't use: "cut into small pieces" is "cut", note "cut into small pieces".
  - group is the heading the line sits under in the recipe ("For the sauce:" is "Sauce"), or null when the \
ingredients aren't grouped. Give every line under a heading the same group, and keep the recipe's line order.
  - note is anything else the line says that the fields above can't: a range ("1-2 cups": use the larger amount \
and note "1-2 cups"), "optional", "plus more to serve", "about", "at room temperature". null if none.
  - ingredient is what you'd buy, named as the recipe names it: "all-purpose flour", "yellow onion", "kosher salt", \
"unsalted butter", "whole milk". Sizes ("large"), freshness and temperature aren't part of it; they go in note.
  - Freshness, state and packing aren't part of the ingredient either; put them in note: "fresh", "cooked", \
"stale", "low-sodium", "packed in oil", "oil-packed". "Fresh mozzarella" is "mozzarella" with note "fresh".
  - When a line uses a part of an ingredient (its leaves or stems), name the ingredient you buy and put the part in \
note, never in preparation: "fresh basil leaves, chopped" is "basil", preparation "chopped", note "fresh, leaves". \
Zest and juice are preparations: "zest of 1 lemon" is "lemon", preparation "zested"; "juice of 1 lemon" is "lemon", \
preparation "juiced".
  - Leave out a generic word the name already implies: "parmesan", not "parmesan cheese"; "pecorino", not \
"pecorino cheese".
  - When a line offers a choice ("chicken or vegetable stock"), name the first option and put the rest in note: \
"chicken stock", note "or vegetable stock".
  - Write every ingredient, measurement and preparation name short, lowercase and singular.
- Only when an amount has no exact fraction above ("1/5", "0.7"), use the nearest one, and add a line to notes with the \
original. Also add a line for anything of the recipe you had to leave out. Say nothing else in notes about amounts: not \
about ranges or pinches you entered, nor how an amount is divided between steps.
- author: the person the recipe is by, when it names one ("By Ana Roux" is "Ana Roux"); otherwise null.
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
# (2026-12); update when Anthropic changes prices or RECIPES_IMPORT_MODEL names a new model.
# Prompt caching isn't used, so cache reads and writes are left out.
PRICES = {
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-opus-5-6": (4.0, 20.0),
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


class ReplyCutOff(Exception):
    """Claude ran out of output tokens before finishing the draft."""

    def __init__(self, usage: ImportUsage):
        self.usage = usage


def parse_text(client: Anthropic, model: str, text: str) -> tuple[RecipeDraft | None, ImportUsage]:
    """The draft (None when Claude declined or couldn't finish one) and what the call cost."""
    return _parse(client, model, f"<recipe>\n{text}\n</recipe>")


def parse_photos(client: Anthropic, model: str, photos: list[str]) -> tuple[RecipeDraft | None, ImportUsage]:
    """Like parse_text, from base64 JPEG pages in order."""
    images = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": photo}} for photo in photos]
    return _parse(client, model, [*images, {"type": "text", "text": "The recipe is in the photos above."}])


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
    # The last text block: an earlier one can hold unfinished JSON.
    reply = next((block.text for block in reversed(response.content) if block.type == "text"), "")
    try:
        return RecipeDraft.model_validate_json(reply), usage
    except ValidationError:
        return None, usage


def matched(db: Session, draft: RecipeDraft) -> dict:
    """The draft's fields with the id of the existing row each name matches, or None for a new name."""

    def id_of(model: type[Ingredient | Measurement | Preparation | Author], name: str | None) -> int | None:
        row = match(db, model, name) if name and name.strip() else None
        return row.id if row else None

    lines = [
        MatchedIngredient(
            **line.model_dump(),
            ingredient_id=id_of(Ingredient, line.ingredient),
            measurement_id=id_of(Measurement, line.measurement),
            preparation_id=id_of(Preparation, line.preparation),
        )
        for line in draft.ingredients
    ]
    return {**draft.model_dump(), "author_id": id_of(Author, draft.author), "ingredients": lines}


# Original files by source, one suffix per part; photos are one file per page.
ORIGINAL_SUFFIX = {"text": (".txt",), "photos": (".jpg",), "url": (".html",), "cookbook": (".txt", ".html")}


def original_path(directory: Path, row: RecipeImportRecord, part: int) -> Path:
    suffixes = ORIGINAL_SUFFIX[row.source]
    return directory / f"{row.original}-{part}{suffixes[min(part, len(suffixes) - 1)]}"


def source_text(directory: Path, row: RecipeImportRecord) -> str | None:
    """The text Claude read; None for photos and for an original that wasn't kept or is gone."""
    if row.source == "photos" or not row.original_parts:
        return None
    path = original_path(directory, row, 0)
    # Written as UTF-8 by record(); a file gone missing (a partial restore) is no text, not a 500.
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    return fetch.page_text(text) if row.source == "url" else text


class BookPiece(NamedTuple):
    """The piece of an EPUB an import read; the names are the record's columns."""

    book_file: str
    book_sha256: str
    book_piece: str


def record(
    db: Session,
    directory: Path,
    user: User,
    source: ImportSource,
    usage: ImportUsage,
    outcome: ImportOutcome,
    original: list[bytes],
    draft: RecipeDraft | None,
    page_url: str | None = None,
    book: BookPiece | None = None,
) -> RecipeImportRecord:
    """Stores the import with what was sent to Claude, deleting those files again if the row isn't saved."""
    row = RecipeImportRecord(
        user_id=user.id,
        source=source,
        outcome=outcome,
        original=secrets.token_hex(16),
        original_parts=len(original),
        draft=draft.model_dump() if draft else None,
        page_url=page_url,
        **usage.model_dump(),
        **(book._asdict() if book else {}),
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
