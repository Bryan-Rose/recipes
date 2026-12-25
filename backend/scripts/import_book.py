"""Import every recipe of an EPUB cookbook with the Claude API, one book at a time.

Run from the backend/ directory; it uses backend/.env. Without --run it only prints what it would import, for free:

    uv run python -m scripts.import_book book.epub --user alice
    uv run python -m scripts.import_book book.epub --user alice --run --limit 5   # the first 5 left; costs money
    uv run python -m scripts.import_book book.epub --user alice --run             # the rest

Running a book again skips the recipes already saved. Each recipe is compared with the book's text and the summary lists
the differences (services/audit.py), but nobody reviews what is saved, so look over the first few, and back up the database
first: there is no way to undo a whole book.
"""

import argparse
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import anthropic
import httpx2
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import SessionLocal
from app.models import Author, Cookbook, Ingredient, Measurement, Preparation, Recipe, RecipeImportRecord, User
from app.schemas.audit import FlagKind
from app.schemas.imports import RecipeDraft
from app.schemas.recipes import ImageUpload, RecipeCreate
from app.services import audit, cookbooks, epub, images, imports, recipes
from app.services.matching import match


class NotSavedError(Exception):
    """Why a piece didn't become a recipe."""


class Target(NamedTuple):
    """The cookbook to save under: the stored row's id, or None to create it with the first recipe."""

    title: str
    author: str
    cookbook_id: int | None


def saved_pieces(db: Session, sha256: str) -> dict[str, Recipe]:
    """The recipes already imported from this book, by the piece each was read from."""
    query = (
        select(RecipeImportRecord.book_piece, Recipe)
        .join(Recipe, Recipe.id == RecipeImportRecord.recipe_id)
        .where(RecipeImportRecord.book_sha256 == sha256)
    )
    return {piece: recipe for piece, recipe in db.execute(query) if piece is not None}


def find_target(db: Session, book: epub.Book, saved: dict[str, Recipe], title: str | None, author: str | None) -> Target:
    used = next((recipe.cookbook for recipe in saved.values() if recipe.cookbook), None)
    if used:
        same_author = author is None or getattr(match(db, Author, author), "id", None) == used.author_id
        if (title and title.lower() != used.name.lower()) or not same_author:
            raise SystemExit(
                f"This book's recipes are already under {used.name!r} by {used.author.name}. To change that, edit the cookbook in the app."
            )
        return Target(used.name, used.author.name, used.id)
    title, author = title or book.title, author or book.author
    if not title or not author:
        raise SystemExit("The book's file names no title or author; give them with --title and --author.")
    row = match(db, Author, author)
    if row is None:
        return Target(title, author, None)
    return Target(title, row.name, db.scalar(select(Cookbook.id).where(Cookbook.name == title, Cookbook.author_id == row.id)))


def match_or_add[M: (Ingredient, Measurement, Preparation, Author)](db: Session, model: type[M], name: str, added: Counter[str]) -> int:
    """The id of the row the name matches, or of a new one, not committed yet."""
    if not name.strip():
        raise NotSavedError(f"an ingredient line has no {model.__name__.lower()}")
    row = match(db, model, name)
    if row is None:
        row = model(name=name.strip())
        db.add(row)
        db.flush()
        added[model.__tablename__] += 1
    return row.id


# What a flag means, for the summary; the original page says it in its own words (frontend/src/components/AuditPanel.tsx).
FLAG_TEXT: dict[FlagKind, str] = {
    "amount": "another amount",
    "range": "a range without its note",
    "rounded": "rounded without a note",
    "missing_line": "missing ingredient",
    "extra_line": "ingredient not in the book",
    "unchecked_line": "couldn't check",
    "missing_step": "missing step",
    "changed_step": "reworded step",
    "extra_step": "step not in the book",
    "unchecked_method": "couldn't check the steps",
}


def describe(flag: audit.Flag) -> str:
    sides = [f"book: {flag.source}" if flag.source else "", f"saved: {flag.recipe}" if flag.recipe else ""]
    return ": ".join((FLAG_TEXT[flag.kind], " | ".join(side for side in sides if side))).removesuffix(": ")


def picture(book: epub.Book, path: str | None) -> ImageUpload | None:
    try:
        return images.to_upload(book.read(path) or b"") if path else None
    except images.UnreadableImageError as exc:
        print(f"      left out a picture that can't be read ({path}): {exc}")
        return None


def save(
    db: Session, settings: Settings, user: User, book: epub.Book, piece: epub.Piece, draft: RecipeDraft, import_id: int, target: Target
) -> tuple[Recipe, Counter[str]]:
    """Saves the recipe, the names it adds and, for the first one, its cookbook: all of it or nothing."""
    if not draft.ingredients or not draft.steps:
        raise NotSavedError("no ingredients or no steps")
    added: Counter[str] = Counter()
    try:
        cookbook_id = target.cookbook_id
        if cookbook_id is None:
            cookbook = Cookbook(name=target.title, author_id=match_or_add(db, Author, target.author, Counter()))
            db.add(cookbook)
            db.flush()
            cookbook_id = cookbook.id
        lines = [
            {
                "ingredient_id": match_or_add(db, Ingredient, line.ingredient, added),
                "measurement_id": match_or_add(db, Measurement, line.measurement, added),
                "preparation_id": match_or_add(db, Preparation, preparation, added)
                if (preparation := (line.preparation or "").strip())
                else None,
                "amount_numerator": line.amount_numerator,
                "amount_denominator": line.amount_denominator,
                "group": (line.group or "").strip() or None,
                "note": (line.note or "").strip() or None,
            }
            for line in draft.ingredients
        ]
        recipe_in = RecipeCreate.model_validate(
            {
                **draft.model_dump(include={"name", "servings", "active_cook_time", "inactive_cook_time", "notes"}),
                "cookbook_id": cookbook_id,
                "cookbook_page": piece.page,
                "recipe_ingredients": lines,
                "requirements": [{"name": name} for name in draft.requirements],
                "steps": [{"text": step} for step in draft.steps],
                "image": picture(book, piece.photo),
                "import_id": import_id,
            }
        )
        return recipes.create_recipe(db, recipe_in, user.id, settings.images_dir), added
    except ValidationError as exc:
        db.rollback()
        error = exc.errors()[0]
        raise NotSavedError(f"{'.'.join(map(str, error['loc']))}: {error['msg']}") from exc
    except IntegrityError as exc:
        db.rollback()
        # Every other row it writes is new or was just matched, so only the recipe's name can clash.
        raise NotSavedError(f"the cookbook already has a recipe named {draft.name!r}") from exc
    except NotSavedError:
        db.rollback()
        raise


def report(book: epub.Book, layout: str, pieces: Sequence[epub.Piece], todo: Sequence[epub.Piece], done: set[int], target: Target) -> None:
    print(f"{target.title!r} by {target.author} ({'already in the app' if target.cookbook_id else 'a new cookbook'})")
    counts = ", ".join(f"{name} {sum(p.is_recipe for p in book.split(name))}" for name in epub.LAYOUTS)
    print(f"Split by {layout}; recipes found by each layout: {counts}\n")
    chosen = {piece.number for piece in todo}
    for piece in pieces:
        state = "saved" if piece.number in done else "import" if piece.number in chosen else "-"
        page = f"p. {piece.page}" if piece.page else "no page"
        photo = piece.photo.rsplit("/", 1)[-1] if piece.photo else "no photo"
        print(f"{piece.number:4} {state:7} {piece.title[:60]:60} {len(piece.text):6} chars  {page:8} {photo}")
    print(f"\n{len(todo)} to import, {len(done)} already saved, {len(pieces) - len(todo) - len(done)} left out")


def numbers(text: str) -> set[int]:
    return {int(part) for part in text.split(",")}


def main(argv: list[str] | None = None, http_client: httpx2.Client | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("book", type=Path, metavar="BOOK.epub")
    parser.add_argument("--user", required=True, help="who the recipes are credited to")
    parser.add_argument("--run", action="store_true", help="read the recipes with Claude and save them")
    parser.add_argument("--title", help="the cookbook's name, if not as the file gives it")
    parser.add_argument("--author", help="the cookbook's author, if not as the file gives it")
    parser.add_argument("--split", choices=epub.LAYOUTS, help="how the book is split, if not as chosen by itself")
    parser.add_argument(
        "--photos", choices=epub.SIDES, default="after", help="where a photo without a caption sits, seen from its recipe (default: after)"
    )
    parser.add_argument("--skip", type=numbers, default=set(), metavar="7,9", help="pieces to leave out")
    parser.add_argument("--include", type=numbers, default=set(), metavar="12", help="pieces to import that don't look like recipes")
    parser.add_argument("--limit", type=int, help="stop after this many recipes")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.run and (not settings.import_enabled or settings.anthropic_api_key is None):
        raise SystemExit("set RECIPES_ANTHROPIC_API_KEY first")
    try:
        book = epub.Book(args.book)
    except (OSError, epub.EpubError) as exc:
        raise SystemExit(str(exc)) from exc

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == args.user))
        if user is None:
            raise SystemExit(f"no user {args.user!r}")
        saved = saved_pieces(db, book.sha256)
        # A piece's number means something only within its layout.
        used_layout = next((piece.split("-")[0] for piece in saved), None)
        if used_layout and args.split not in (None, used_layout):
            raise SystemExit(f"This book was imported with --split {used_layout}; another would import its recipes twice.")
        layout = args.split or used_layout or book.layout()
        target = find_target(db, book, saved, args.title, args.author)

        pieces = book.split(layout)
        if unknown := (args.skip | args.include) - {piece.number for piece in pieces}:
            raise SystemExit(f"no piece {', '.join(map(str, sorted(unknown)))}")
        book.choose_photos(pieces, args.photos)
        done = {int(piece.split("-")[1]) for piece in saved}
        todo = [p for p in pieces if (p.is_recipe or p.number in args.include) and p.number not in args.skip | done][: args.limit]
        report(book, layout, pieces, todo, done, target)
        if not args.run:
            print("Nothing was read or saved. Add --run to import them.")
            return

        assert settings.anthropic_api_key is not None  # checked above
        client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value().strip(), base_url=settings.anthropic_base_url, http_client=http_client
        )
        run(db, settings, client, user, book, args.book.name, layout, todo, target, skipped=len(done))


def run(
    db: Session,
    settings: Settings,
    client: anthropic.Anthropic,
    user: User,
    book: epub.Book,
    file_name: str,
    layout: str,
    todo: Sequence[epub.Piece],
    target: Target,
    skipped: int,
) -> None:
    count, cost, unpriced, added = 0, 0.0, 0, Counter()
    failed: list[str] = []
    flagged: dict[str, list[str]] = {}
    unchecked = 0
    stopped = None
    print()
    for done, piece in enumerate(todo, 1):
        name = f"{piece.number} {piece.title}"
        try:
            draft, usage = imports.parse_text(client, settings.import_model, piece.text)
            outcome = "draft" if draft else "no_draft"
        except imports.ReplyCutOff as exc:
            draft, usage, outcome = None, exc.usage, "cut_off"
        except anthropic.APIError as exc:
            # The next piece would most likely fail the same way: no credit, a bad key, an outage.
            stopped = f"Stopped at {name}: Claude's API failed ({exc})"
            break
        cost, unpriced = cost + (usage.cost_usd or 0), unpriced + (usage.cost_usd is None)
        source = imports.BookPiece(file_name, book.sha256, f"{layout}-{piece.number}")
        original = [piece.text.encode(), piece.html.encode()]
        row = imports.record(db, settings.imports_dir, user, "cookbook", usage, outcome, original, draft, book=source)
        try:
            if draft is None:
                raise NotSavedError("too long to read in one go" if outcome == "cut_off" else "Claude couldn't read a recipe from it")
            recipe, new = save(db, settings, user, book, piece, draft, row.id, target)
        except NotSavedError as exc:
            failed.append(f"{name}: {exc}")
            print(f"{done}/{len(todo)} NOT SAVED {failed[-1]}")
            continue
        count, added = count + 1, added + new
        print(f"{done}/{len(todo)} {recipe.name}")
        if saved := audit.get_recipe(db, recipe.id):
            result = audit.audit(saved, settings.imports_dir)
            unchecked += result.status == "not_checkable"
            if result.flags:
                flagged[name] = [describe(flag) for flag in result.flags]
        if target.cookbook_id is None and recipe.cookbook:
            target = target._replace(cookbook_id=recipe.cookbook_id)
            if cover := picture(book, book.cover):
                cookbooks.set_image(db, recipe.cookbook, settings.images_dir, cover)

    print(f"\n{count} saved, {skipped} skipped (already saved), {len(failed)} failed")
    for reason in failed:
        print(f"  {reason}")
    print(f"Checked against the book: {len(flagged)} flagged, {unchecked} couldn't be checked")
    for name, flags in flagged.items():
        print(f"  {name}")
        for flag in flags:
            print(f"    {flag}")
    print(f"Cost: ${cost:.2f}" + (f", and {unpriced} reads of a model with no known price" if unpriced else ""))
    print(
        "New names: " + ", ".join(f"{added[model.__tablename__]} {model.__tablename__}" for model in (Ingredient, Measurement, Preparation))
    )
    if stopped:
        raise SystemExit(f"{stopped}. Run it again to go on from there.")


if __name__ == "__main__":
    main()
