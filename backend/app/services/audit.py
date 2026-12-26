"""Compares a recipe with the source its import read, by fixed rules and without Claude.

Whatever the rules can't settle is flagged as unchecked, never passed. Nothing is stored but the "Checked" mark.
"""

import hashlib
import html
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any, NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload, undefer

from app.models import Ingredient, Recipe, RecipeImportRecord, RecipeIngredient
from app.schemas.audit import FlagKind, Origin, Reason, Status
from app.schemas.imports import RecipeDraft
from app.services import fetch
from app.services.epub import INGREDIENT_LINE
from app.services.imports import source_text
from app.services.matching import name_key

## Words and amounts

# Each standard unit and how sources write it, besides its plural. "T" and "t" are told apart in _unit.
_UNITS = {
    "teaspoon": ("tsp", "teasp"),
    "tablespoon": ("tbsp", "tbs", "tbl", "tblsp"),
    "cup": ("c",),
    "fluid ounce": ("fl oz", "fl ounce"),
    "pint": ("pt",),
    "quart": ("qt",),
    "gallon": ("gal",),
    "milliliter": ("ml", "millilitre"),
    "liter": ("l", "litre"),
    "ounce": ("oz",),
    "pound": ("lb",),
    "gram": ("g", "gm", "gr", "gramme"),
    "kilogram": ("kg", "kilo", "kilogramme"),
}
_UNIT_OF = {name: unit for unit, names in _UNITS.items() for name in (unit, *names)}
# Pieces a source counts by: "3 garlic cloves" isn't three whole garlics.
_PIECES = frozenset(
    "clove sprig can jar package pkg stick slice bunch head handful stalk rib sheet ear bottle bag box pinch dash".split()  # noqa: SIM905
)
_NUMBERS = {
    word: Fraction(value)
    for value, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)  # noqa: SIM905
} | {"half": Fraction(1, 2), "dozen": Fraction(12)}
_VAGUE = frozenset(("few", "couple", "some", "several", "generous", "little", "splash", "glug", "knob"))
_DENOMINATORS = (1, 2, 3, 4, 8)  # what a recipe line can store (schemas/fields.py)
_THIRDS = {33: 1, 66: 2, 67: 2}  # hundredths that mean thirds: "0.33" is 1/3

# Words that say nothing about which ingredient a line is.
_WEAK = frozenset(
    "a an the of and or to for in into with without from if as at by on plus more about each your not such like "  # noqa: SIM905
    "fresh freshly dried dry ground large small medium extra good whole hot cold warm room temperature taste serving serve garnish "
    "optional needed divided chopped finely coarsely roughly thinly sliced minced grated diced peeled cut piece pieces pinch red "
    "green black white yellow light dark brown raw ripe organic unsalted low sodium".split()
)

_NUMBER = r"(?:\d{1,9} \d{1,9}/[1-9]\d{0,8}|\d{1,9}/[1-9]\d{0,8}|\d{1,9}(?:\.\d{1,9})?|\.\d{1,9})"
_QUANTITY = re.compile(
    rf"(?<![\w/.-])({_NUMBER})(?:-?\s*(?:-|to|or)\s*({_NUMBER}))?(-?)\s*(?:heaping |scant |level |packed |rounded |generous )*"
)
_STEP_NUMBER = re.compile(r"^\s*(?:step\s*)?\d+\s*[.):]\s+(?=\D)", re.IGNORECASE)


def _plain(text: str) -> str:
    """The text with one form of each fraction, dash and quote: "1¾" is "1 3/4"."""
    text = re.sub(r"[º°˚]", " ", html.unescape(text))
    text = re.sub(r"([¼½¾⅐-⅞])", r" \1", text)
    text = unicodedata.normalize("NFKC", text).replace("\u2044", "/")
    text = re.sub(r"[‐‑‒–—−]", "-", re.sub(r"[‘’ʼ]", "'", text))
    text = re.sub(r"(\d) and (?:a )?(\d+/\d+|half\b)", r"\1 \2", text)
    return re.sub(r"\s+", " ", re.sub(r"(\d) half\b", r"\1 1/2", text)).strip()


# Comparing asks for the same few lines and names again and again: without this cache, checking a cookbook takes three times as long.
@lru_cache(4096)
def _tokens(text: str) -> tuple[str, ...]:
    """The text's words and numbers without case, accents or punctuation, for comparing wording."""
    text = "".join(c for c in unicodedata.normalize("NFD", _plain(text).lower()) if not unicodedata.combining(c))
    return tuple(re.findall(r"\d+(?:[./]\d+)?|[^\W\d_]+", text.replace("'", "")))


@lru_cache(4096)
def _stem(word: str) -> str:
    """Enough for "tomatoes" and "tomato", "zest" and "zested", "juice" and "juiced" to meet."""
    word = name_key(word)
    return re.sub(r"(ed|e)$", "", word) if len(word) > 4 else word


@lru_cache(4096)
def _stems(text: str) -> tuple[str, ...]:
    return tuple(_stem(token) for token in _tokens(text) if not token[0].isdigit())


_WEAK_STEMS = frozenset(_stem(word) for word in _WEAK)


@lru_cache(4096)
def _telling(text: str) -> frozenset[str]:
    """The stems that tell which ingredient this is; all of them for a name of weak words only."""
    stems = frozenset(_stems(text))
    return stems - _WEAK_STEMS or stems


def _number(text: str) -> Fraction:
    value = sum((Fraction(part) for part in text.split()), Fraction(0))
    hundredths = value % 1 * 100
    if "." in text and int(hundredths) in _THIRDS:
        return value // 1 + Fraction(_THIRDS[int(hundredths)], 3)
    return value


def _unit(text: str) -> str | None:
    """The standard unit the text starts with."""
    if letter := re.match(r"([Tt])(?:\.|\b)(?!')", text):
        return "tablespoon" if letter[1] == "T" else "teaspoon"
    words = re.findall(r"[^\W\d_]+", text.lower())[:2]
    for size in (2, 1):
        if (unit := _UNIT_OF.get(name_key(" ".join(words[:size])))) and re.match(r"\s*[^\W\d_]", text):
            return unit
    # Too short for name_key to take the plural off.
    return {"lbs": "pound", "oz": "ounce", "cs": "cup"}.get(words[0]) if words and re.match(r"[^\W\d_]", text) else None


class Quantity(NamedTuple):
    low: Fraction
    high: Fraction
    unit: str | None  # a standard unit, or None for a count of whatever the line names

    @property
    def is_range(self) -> bool:
        return self.low != self.high


@dataclass
class SourceLine:
    """An ingredient line of the source, taken apart."""

    text: str
    parts: list[Quantity] = field(default_factory=list)  # more than one when the line adds them up
    shares: list[Quantity] = field(default_factory=list)  # how it divides its amount: "3 cloves: 1 grated, 2 sliced"
    part_words: list[frozenset[str]] = field(default_factory=list)  # what the line says of each part
    share_words: list[frozenset[str]] = field(default_factory=list)
    equivalents: list[Quantity] = field(default_factory=list)  # the same amount in another unit
    sizes: list[Quantity] = field(default_factory=list)  # what a container can hold: "2 (15-ounce) cans"
    vague: bool = False  # an amount no number stands for ("a generous glug")
    stems: tuple[str, ...] = ()
    pieces: frozenset[str] = frozenset()  # what it counts, such as cloves or cans

    def __post_init__(self) -> None:
        self.stems = _stems(self.text)


def _numerals(text: str) -> str:
    """Number words as digits where they are an amount: "Two lemons", "juice of half a lemon"."""
    text = re.sub(r"\bhalf (?:a |of a |an )?dozen\b", "6", _plain(text), flags=re.IGNORECASE)
    text = re.sub(r"\ba dozen\b", "12", text, flags=re.IGNORECASE)
    words = "|".join(_NUMBERS)
    return re.sub(rf"(?<![\w-])({words})\b(?!-)", lambda word: str(_NUMBERS[word[1].lower()]), text, flags=re.IGNORECASE)


def _quantities(text: str) -> Iterable[tuple[int, Quantity, bool]]:
    """Each amount in the text with where it starts, and whether a hyphen ties it to its unit ("28-ounce")."""
    for found in _QUANTITY.finditer(text):
        rest = text[found.end() :]
        if re.match(r"(inch|inches|\"|in\.|cm|mm|%|percent)", rest, re.IGNORECASE):
            continue  # a size, never an amount
        low = _number(found[1])
        high = _number(found[2]) if found[2] else low
        if high > 0:
            yield found.start(), Quantity(min(low, high), max(low, high), _unit(rest)), bool(found[3])


def _words_after(text: str, starts: list[int]) -> list[frozenset[str]]:
    """The words from each of the places in the text up to the next one, but not after a comma: "butter, melted" is said of all."""
    return [frozenset(_stems(text[start:end].split(",")[0])) for start, end in pairwise([*starts, len(text)])]


def parse_line(text: str) -> SourceLine:
    line = SourceLine(text)
    plain = _numerals(text)
    # Brackets become spaces of the same length, so that positions stay comparable.
    outside = re.sub(r"\([^)]*\)?", lambda bracket: " " * len(bracket[0]), plain)
    inside = [quantity for bracket in re.findall(r"\(([^)]*)", plain) for _, quantity, _ in _quantities(bracket)]
    main = outside.split(",")[0]
    line.vague = bool(_VAGUE & set(_tokens(main)))
    end = 0
    starts = []
    for start, quantity, tied in _quantities(outside):
        before = outside[:start].rstrip().lower()
        if line.parts and quantity.unit:
            line.sizes.append(quantity)
        if not line.parts and tied and quantity.unit:  # "14½-ounce can": one of that size
            line.parts.append(Quantity(Fraction(1), Fraction(1), None))
            line.sizes.append(quantity)
            line.equivalents.append(quantity)
            starts.append(start)
        elif not line.parts or re.search(r"(\bplus|\+|\band)$", before) and not tied:
            line.parts.append(quantity)
            starts.append(start)
        elif re.search(r"(/|\bor|=)$", before) and quantity.unit and quantity.unit != line.parts[0].unit and len(before) - end < 25:
            line.equivalents.append(quantity)
        elif tied and quantity.unit and line.parts[0].high == 1:
            line.equivalents.append(quantity)  # "1 28-ounce can"
        end = start
    line.sizes += [quantity for quantity in inside if quantity.unit]
    line.part_words = _words_after(outside, starts)
    if not line.parts and re.match(r"(an?|juice of an?|zest of an?)\b", main, re.IGNORECASE) and not line.vague:
        unit = _unit(re.sub(r"^.*?\ban?\s+", "", main, count=1, flags=re.IGNORECASE))
        line.parts.append(Quantity(Fraction(1), Fraction(1), unit))
    if line.parts and (line.parts[0].unit or line.parts[0].high == 1):
        line.equivalents += [quantity for quantity in inside if quantity.unit]  # "1 cup (240 ml)", "1 (28-ounce) can"
    if len(line.parts) == 1:
        divided = outside.partition(":")[2]
        found = [(start, quantity._replace(unit=line.parts[0].unit)) for start, quantity, _ in _quantities(divided)]
        shares = [quantity for _, quantity in found]
        if len(shares) > 1 and sum(share.high for share in shares) == line.parts[0].high:
            line.shares, line.share_words = shares, _words_after(divided, [start for start, _ in found])
    line.pieces = _PIECES.intersection(name_key(token) for token in _tokens(main))
    return line


## The recipe


class Line(NamedTuple):
    amount: Fraction
    unit: str
    names: tuple[str, ...]  # the ingredient's name first, then its aliases
    preparation: str
    note: str

    @property
    def measure(self) -> str:
        whole, rest = divmod(self.amount, 1)
        number = " ".join(str(part) for part in (whole, rest) if part) or "0"
        return f"{number} {self.unit}"

    def __str__(self) -> str:
        return f"{self.measure} {self.names[0]}"


class Content(NamedTuple):
    """A saved recipe or a draft, as far as it is compared."""

    lines: list[Line]
    steps: list[str]
    notes: str
    title: str
    groups: frozenset[str]


def content_of(recipe: Recipe) -> Content:
    lines = [
        Line(
            Fraction(item.amount_numerator, item.amount_denominator),
            item.measurement.name,
            (item.ingredient.name, *(alias.name for alias in item.ingredient.aliases)),
            item.preparation.name if item.preparation else "",
            item.note or "",
        )
        for item in recipe.recipe_ingredients
    ]
    groups = frozenset(item.group for item in recipe.recipe_ingredients if item.group)
    return Content(lines, [step.text for step in recipe.steps], recipe.notes or "", recipe.name, groups)


def draft_content(draft: RecipeDraft) -> Content:
    lines = [
        Line(
            Fraction(item.amount_numerator, item.amount_denominator),
            item.measurement,
            (item.ingredient,),
            item.preparation or "",
            item.note or "",
        )
        for item in draft.ingredients
    ]
    groups = frozenset(item.group for item in draft.ingredients if item.group)
    return Content(lines, draft.steps, draft.notes or "", draft.name, groups)


## The source


class Source(NamedTuple):
    lines: list[str]
    # A web page's recipe data names its ingredients and steps, so nothing needs working out.
    ingredients: list[str] | None = None
    steps: list[str] | None = None
    open_ended: bool = False  # a page's visible text, where comments follow the method


def _json_steps(node: Any) -> list[str]:
    """recipeInstructions is text, a list of texts or steps, or sections of steps."""
    if isinstance(node, str):
        return [line for line in re.split(r"\n+|(?:<[^>]*>\s*)+", html.unescape(node)) if line.strip()]
    if isinstance(node, list):
        return [step for item in node for step in _json_steps(item)]
    if isinstance(node, dict):
        return _json_steps(node.get("itemListElement") or node.get("text") or node.get("name"))
    return []


def read_page(text: str) -> Source:
    """What fetch.page_text gave Claude: a schema.org Recipe as JSON, or the page's visible text."""
    try:
        recipe = json.loads(text)
    except ValueError, RecursionError:
        recipe = None
    if not isinstance(recipe, dict):
        return Source(text.split("\n"), open_ended=True)
    ingredients = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
    ingredients = [ingredients] if isinstance(ingredients, str) else ingredients
    names = [re.sub(r"<[^>]*>", "", html.unescape(item)) for item in ingredients if isinstance(item, str)]
    return Source([], [name for name in names if name.strip()], _json_steps(recipe.get("recipeInstructions")))


_YIELD_OR_TIME = re.compile(
    r"^((serves|makes|yields?|servings?|feeds)\b.{0,60}|\d+( ?(-|to) ?\d+)? (servings|portions)"
    r"|serve \d+( ?(-|to) ?\d+)?"  # a misprint for "serves"; "Serve warm" is a step
    r"|(prep(aration)?|cook(ing)?|total|active|inactive|hands-on|start to finish)( time\b.{0,40}|\s*:.{0,60})"
    r"|\d+( ?(-|to) ?\d+)? (minutes?|mins?|hours?|hrs?))$",
    re.IGNORECASE,
)
_TIMED_STEP = re.compile(r"^\d+( ?(-|to) ?\d+)? (seconds?|minutes?|mins?|hours?|hrs?) \w", re.IGNORECASE)
_SECTION = frozenset(("ingredients", "ingredient", "directions", "instructions", "method", "preparation", "steps", "notes", "note", "tips"))
_SMALL_WORDS = frozenset("a an the of and or to for in with on from if it".split())  # noqa: SIM905
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*$")


def _is_heading(line: str, groups: frozenset[str], shouting: bool) -> bool:
    if INGREDIENT_LINE.match(line):
        return False
    words = _tokens(line)
    bare = words[1:] if words[:1] == ("for",) else words
    bare = bare[1:] if bare[:1] == ("the",) else bare
    known = {_tokens(group) for group in groups}
    return (
        line.endswith(":")
        or (words[:2] == ("for", "the") and len(words) <= 7 and not _SENTENCE_END.search(line))
        or bare in known
        or (len(words) == 1 and words[0] in _SECTION)
        or (line.isupper() and not shouting)
    )


def _is_title_case(line: str) -> bool:
    """A heading or tip title between or after the steps ("Swap It Out"), where no ingredient is expected."""
    words = re.findall(r"[^\W\d_][\w'’]*", line)
    return 0 < len(words) <= 8 and not _SENTENCE_END.search(line) and all(w[0].isupper() or w.lower() in _SMALL_WORDS for w in words)


def _in_order(needle: str, haystack: str) -> bool:
    return f" {needle} " in f" {haystack} "


def split_lines(source: Source, recipe: Content, titles: Iterable[str]) -> tuple[list[str], list[str]]:
    """The source's ingredient lines and its method. Every line from the first ingredient on is in one of them, or is a
    heading or about yield or time."""
    lines = [line.strip() for line in source.lines if line.strip()]
    steps = " ".join(" ".join(_tokens(step)) for step in recipe.steps)
    sentences = {" ".join(_tokens(sentence)) for sentence in _sentences(recipe.steps)}
    named = [_telling(name) for item in recipe.lines for name in item.names]
    starts = [line for line in lines if INGREDIENT_LINE.match(line)]
    shouting = bool(starts) and all(line == line.upper() for line in starts)
    title_keys = {_tokens(title) for title in titles}

    def is_method(line: str) -> bool:
        words = _tokens(line)
        if _STEP_NUMBER.match(line) or _TIMED_STEP.match(line):
            return True
        # An ingredient's own line can be repeated in a step, so one that starts as such needs more of a match.
        if " ".join(words) in sentences or len(words) >= (7 if INGREDIENT_LINE.match(line) else 4) and _in_order(" ".join(words), steps):
            return True
        if not _SENTENCE_END.search(line):
            return False
        return len(words) > 8 or not any(name <= set(_stems(line)) for name in named)

    def is_aside(line: str) -> bool:
        return bool(_YIELD_OR_TIME.match(_plain(line))) or _is_heading(line, recipe.groups, shouting)

    def is_title(index: int) -> bool:
        words = _tokens(lines[index])
        return words in title_keys or (index == 0 and not INGREDIENT_LINE.match(lines[0]))

    ingredients: list[str] = []
    method: list[str] = []
    in_block, begun = False, False
    for index, line in enumerate(lines):
        if is_aside(line) or (is_title(index) and not begun):
            continue
        if is_method(line):
            in_block = False
        elif INGREDIENT_LINE.match(line):
            if not begun:
                ingredients += _above(lines, index, is_aside, is_title)
            in_block = begun = True
        if in_block:
            ingredients.append(line)
        elif begun and not (_is_title_case(line) and not _STEP_NUMBER.match(line)):
            method.append(line)
    return ingredients, method


def _above(lines: list[str], start: int, is_aside, is_title) -> list[str]:
    """The lines without an amount directly above the first ingredient, down from where the story ends."""
    first = start
    while first and not is_aside(lines[first - 1]) and not is_title(first - 1):
        words = len(_tokens(lines[first - 1]))
        if words > 12 or (words >= 6 and _SENTENCE_END.search(lines[first - 1])):
            break
        first -= 1
    return lines[first:start]


## Comparing


class Flag(NamedTuple):
    kind: FlagKind
    source: str | None
    recipe: str | None
    key: str = ""  # the recipe's side without any name, so a merge or rename doesn't make it another flag
    origin: Origin = "unknown"

    @property
    def identity(self) -> str:
        return json.dumps([self.kind, self.source, self.key], ensure_ascii=False)


def _unit_fits(line: Line, quantity: Quantity, source: SourceLine) -> bool:
    unit = line.unit
    if quantity.unit:
        return _UNIT_OF.get(name_key(unit), name_key(unit)) == quantity.unit
    words = [name_key(word) for word in _tokens(unit)]
    if size := next((size for _, size, _ in _quantities(_plain(unit)) if size.unit), None):  # "14.5-ounce can"
        if not any((size.high, size.unit) == (given.high, given.unit) for given in source.sizes):
            return False
        words = words[-1:]
    if any(word in _UNIT_OF for word in words):
        return False
    written = {name_key(token) for token in _tokens(source.text)}
    if words == ["whole"]:  # "1 whole cinnamon stick" is right, "3 whole garlic" for 3 cloves isn't
        return not source.pieces - {name_key(token) for name in line.names for token in _tokens(name)}
    return all(word in written or (word == "package" and "pkg" in written) for word in words)


@lru_cache(4096)
def _nearest(value: Fraction) -> set[Fraction]:
    """The amounts a line can store that are closest to value: value itself when it can be stored."""
    options = {Fraction(max(round(value * d), 1), d) for d in _DENOMINATORS}
    best = min(abs(option - value) for option in options)
    return {option for option in options if abs(option - value) == best}


def _numbers_in(text: str) -> set[Fraction]:
    return {number for _, quantity, _ in _quantities(_numerals(text)) for number in (quantity.low, quantity.high)}


_MILD: tuple[FlagKind, ...] = ("range", "rounded")
_WORST_FIRST: tuple[FlagKind, ...] = ("amount", "unchecked_line", "range", "rounded")


def _worst(problems: Iterable[str | None], kinds: tuple[FlagKind, ...]) -> FlagKind | None:
    """The first of the kinds that is among the problems."""
    for kind in kinds:
        if kind in problems:
            return kind
    return None


def _amount_problem(line: Line, source: SourceLine, quantity: Quantity, notes: str) -> FlagKind | None:
    """Why the line isn't the quantity; None when it is."""
    if not _unit_fits(line, quantity, source) or line.amount not in _nearest(quantity.high):
        return "amount"
    if line.amount != quantity.high and quantity.high not in _numbers_in(notes):
        return "rounded"
    if quantity.is_range and not {quantity.low, quantity.high} <= _numbers_in(line.note):
        return "range"
    return None


def _problem(line: Line, source: SourceLine, notes: str) -> FlagKind | None:
    """The mildest reason the line isn't one of the source line's amounts."""
    if not source.parts:
        unit = name_key(line.unit)
        written = {name_key(token) for token in _tokens(source.text)}
        plain = unit == "to taste" and not source.vague
        return None if line.amount == 1 and (plain or unit in written) else "unchecked_line"
    problems = [_amount_problem(line, source, quantity, notes) for quantity in (*source.parts, *source.equivalents)]
    if None in problems:
        return None
    return _worst(problems, _MILD) or ("unchecked_line" if source.vague else "amount")


def _recognized(names: Iterable[str], source: SourceLine) -> float:
    """How well the best of the names fits the source line, 0 when none does."""
    written = set(source.stems)
    best = 0.0
    for name in names:
        telling, stems = _telling(name), set(_stems(name))
        if telling & written:
            best = max(best, 0.6 * len(stems & written) / len(stems) + 0.4 * len(stems & written) / len(written))
    return best


def _assign(lines: Sequence[Line], sources: Sequence[SourceLine], notes: str) -> tuple[dict[int, list[int]], list[int]]:
    """The recipe lines (by index) that each source line stands for, found by their names, and the lines left over."""
    scores = []
    for r, line in enumerate(lines):
        for s, source in enumerate(sources):
            if not (name := _recognized(line.names, source)):
                continue
            extra = set(_stems(f"{line.preparation} {line.note}"))
            said = len(extra & set(source.stems)) / len(extra) if extra else 0
            apart = abs(r / len(lines) - s / len(sources))
            fits = _problem(line, source, notes) in (None, "range", "rounded")
            # Names decide; the rest only settles lines whose names fit about as well, such as salt under two headings.
            scores.append((2 * name + 0.4 * fits + 0.3 * said - 0.2 * apart, r, s))
    given: dict[int, list[int]] = {}
    placed: set[int] = set()
    scores.sort(key=lambda score: (-score[0], score[1], score[2]))
    for _, r, s in scores:
        if r not in placed and len(given.get(s, ())) < max(1, len(sources[s].parts)):
            given.setdefault(s, []).append(r)
            placed.add(r)
    # One line can stand for several: "Kosher salt and pepper", "zest and juice of 1 lemon". Each must add something it says.
    for _, r, s in scores:
        if r in placed or s not in given:
            continue
        own = _telling(lines[r].names[0]) | {_stem(word) for word in _tokens(lines[r].preparation)}
        others = {stem for o in given[s] for stem in _stems(" ".join((*lines[o].names, lines[o].preparation)))}
        if (own & set(sources[s].stems)) - others and _problem(lines[r], sources[s], notes) is None:
            given[s].append(r)
            placed.add(r)
    return given, [r for r in range(len(lines)) if r not in placed]


def _half_missing(source: SourceLine, lines: Sequence[Line]) -> bool:
    """Whether a line of two ingredients without amounts ("Kosher salt and pepper") has only one of them."""
    main = _plain(source.text).split(",")[0]
    if source.parts or " and " not in main:
        return False
    said = {stem for line in lines for stem in _stems(" ".join((*line.names, line.preparation, line.note)))}
    return any(not _telling(half) & said for half in main.split(" and "))


class _Held(NamedTuple):
    """A recipe line that has the amount of a source line, or of one part of it."""

    line: Line
    s: int
    part: Quantity
    words: frozenset[str]  # what the source says of that amount


def _hold(sources: list[SourceLine], s: int, lines: Sequence[Line], notes: str) -> list[_Held]:
    source, left, held = sources[s], list(lines), []
    if len(lines) != len(source.parts):
        return []
    for part, words in zip(source.parts, source.part_words or [frozenset(source.stems)], strict=True):
        line = next((line for line in left if _amount_problem(line, source, part, notes) is None), None)
        if line is None:
            return []
        left.remove(line)
        held.append(_Held(line, s, part, words if len(source.parts) > 1 else frozenset(source.stems)))
    return held


def _swapped(a: _Held, b: _Held, sources: list[SourceLine], notes: str) -> bool:
    """Whether the wording says that each of the two lines has the other's amount."""
    if _amount_problem(a.line, sources[b.s], b.part, notes) is None and _amount_problem(b.line, sources[a.s], a.part, notes) is None:
        return False  # the same amount, so there is nothing to swap
    only_a, only_b = a.words - b.words, b.words - a.words

    def said(line: Line) -> set[str]:
        # The parts of one source line often share a note that repeats all of it.
        return set(_stems(" ".join((*line.names, line.preparation, "" if a.s == b.s else line.note))))

    of_a, of_b = said(a.line), said(b.line)
    if a.s != b.s and not (_recognized(a.line.names, sources[b.s]) and _recognized(b.line.names, sources[a.s])):
        return False
    return len(of_a & only_b) + len(of_b & only_a) > len(of_a & only_a) + len(of_b & only_b)


def _compare_lines(recipe: Content, sources: list[SourceLine], draft_recognized: set[int]) -> tuple[list[Flag], set[int]]:
    """The flags of the ingredient lines, and which source lines (by index) a recipe line was recognized as."""
    lines, notes = recipe.lines, recipe.notes
    for source in sources:
        # Either one line for the whole amount or one for each share will do.
        if source.shares and not any(_recognized(line.names, source) and _problem(line, source, notes) is None for line in lines):
            source.parts, source.part_words = source.shares, source.share_words
    given, left = _assign(lines, sources, notes)
    flags: dict[int, Flag] = {}

    def flag(kind: FlagKind, s: int, found: Sequence[int]) -> None:
        shown = "; ".join(str(lines[r]) for r in found) or None
        flags[s] = Flag(kind, sources[s].text, shown, "; ".join(lines[r].measure for r in found))

    for s, found in given.items():
        source = sources[s]
        problems = [_problem(lines[r], source, notes) for r in found]
        worst = _worst(problems, _WORST_FIRST)
        if len(source.parts) > 1 and worst is None:
            # Every amount needs a line of its own.
            open_parts = [part for part in source.parts if all(_amount_problem(lines[r], source, part, notes) for r in found)]
            worst = "amount" if open_parts or len(found) < len(source.parts) else None
        if worst is None and _half_missing(source, [lines[r] for r in found]):
            worst = "unchecked_line"
        if worst:
            flag(worst, s, found)

    held = [item for s, found in given.items() if s not in flags for item in _hold(sources, s, [lines[r] for r in found], notes)]
    for a, b in combinations(held, 2):
        if _swapped(a, b, sources, notes):
            flag("amount", a.s, given[a.s])
            flag("amount", b.s, given[b.s])

    for s in range(len(sources)):
        if s in given:
            continue
        # A name that was changed since, or one that Claude got wrong: only the amount can tell which line it is.
        pair = next((r for r in left if _problem(lines[r], sources[s], notes) is None), None)
        if pair is not None:
            left.remove(pair)
            if s not in draft_recognized:
                flag("unchecked_line", s, [pair])
        else:
            flag("missing_line" if INGREDIENT_LINE.match(sources[s].text) else "unchecked_line", s, [])
    extra = [Flag("extra_line", None, str(lines[r]), lines[r].measure) for r in left]
    return [flags[s] for s in sorted(flags)] + extra, set(given)


def _sentences(texts: Iterable[str]) -> list[str]:
    return [
        sentence.strip()
        for text in texts
        for sentence in re.split(r"(?<=[.!?])[\"”')\]]*\s+(?=[^\sa-z])", _STEP_NUMBER.sub("", text))
        if _tokens(sentence)
    ]


# How alike two sentences must be to be one that was reworded rather than two that have nothing to do with each other.
_REWORDED = 0.6
# How alike a sentence of the method and one of the notes must be for the notes to hold it: nothing shows the two side by side.
_IN_NOTES = 0.75


def _pairs(ours: list[str], theirs: list[str], alike: float) -> list[tuple[int, int]]:
    """The reworded sentences: the closest pairs, each used once."""
    close = []
    for i, a in enumerate(ours):
        matcher = SequenceMatcher(None, autojunk=False)
        matcher.set_seq2(_tokens(a))
        for j, b in enumerate(theirs):
            matcher.set_seq1(_tokens(b))
            if matcher.quick_ratio() >= alike and (ratio := matcher.ratio()) >= alike:
                close.append((-ratio, abs(i - j), i, j))
    pairs, used_i, used_j = [], set(), set()
    for _, _, i, j in sorted(close):
        if i not in used_i and j not in used_j:
            pairs.append((i, j))
            used_i.add(i)
            used_j.add(j)
    return pairs


def _unmatched(sentences: list[str], others: list[str]) -> list[int]:
    """The sentences (by index) the other side doesn't have, whether as a sentence or within its wording."""
    equal = Counter(others)
    here, there = f" {' '.join(sentences)} ", f" {' '.join(others)} "
    left = []
    for index, words in enumerate(sentences):
        if equal[words]:
            equal[words] -= 1
        # A sentence can end in another place on the other side. A short one may be there by chance, and one that is there
        # less often than here ("Season with salt and pepper." twice) was dropped once.
        elif len(words.split()) < 4 or there.count(f" {words} ") < here.count(f" {words} "):
            left.append(index)
    return left


def _compare_steps(recipe: Content, method: list[str], source: Source) -> list[Flag]:
    ours = _sentences([" ".join(method)] if source.open_ended else method)
    theirs = _sentences(recipe.steps)
    if not ours:
        return [Flag("unchecked_method", None, None)] if theirs else []
    ours_in, theirs_in = ([" ".join(_tokens(sentence)) for sentence in side] for side in (ours, theirs))
    open_ours, open_theirs = _unmatched(ours_in, theirs_in), _unmatched(theirs_in, ours_in)
    pairs = _pairs([ours[i] for i in open_ours], [theirs[j] for j in open_theirs], _REWORDED)
    reworded = {open_ours[i]: open_theirs[j] for i, j in pairs}
    flags = [(i, Flag("changed_step", ours[i], theirs[j], " ".join(_tokens(theirs[j])))) for i, j in reworded.items()]

    end = len(ours)
    if source.open_ended:
        end = max((i for i in range(len(ours)) if i not in open_ours or i in reworded), default=-1) + 1
    kept = _sentences([recipe.notes, *(line.note for line in recipe.lines)])
    kept_text = " ".join(" ".join(_tokens(s)) for s in kept)
    unmatched = [i for i in open_ours if i not in reworded and i < end and not _in_order(" ".join(_tokens(ours[i])), kept_text)]
    in_notes = {i for i, _ in _pairs([ours[i] for i in unmatched], kept, _IN_NOTES)}
    flags += [(i, Flag("missing_step", ours[i], None)) for n, i in enumerate(unmatched) if n not in in_notes]
    flags += [
        (len(ours), Flag("extra_step", None, theirs[j], " ".join(_tokens(theirs[j])))) for j in open_theirs if j not in reworded.values()
    ]
    if source.open_ended:
        flags.append((len(ours), Flag("unchecked_method", None, None)))
    return [flag for _, flag in sorted(flags, key=lambda item: item[0])]


def _compare(source: Source, recipe: Content, titles: list[str], recognized: set[int]) -> tuple[list[Flag], set[int]] | None:
    if source.ingredients is not None:
        ingredients = [line for line in source.ingredients if not _is_heading(line.strip(), recipe.groups, False)]
        method = source.steps or []
    else:
        ingredients, method = split_lines(source, recipe, titles)
    if not ingredients:
        return None
    flags, found = _compare_lines(recipe, [parse_line(line) for line in ingredients], recognized)
    return flags + _compare_steps(recipe, method, source), found


def compare(source: Source, recipe: Content, draft: Content | None = None) -> list[Flag] | None:
    """Where the recipe differs from the source; None when the source has no ingredient lines to compare with."""
    titles = [recipe.title, *([draft.title] if draft else [])]
    result = _compare(source, recipe, titles, set())
    if result is None or draft is None or not result[0]:
        return result and result[0]
    before = _compare(source, draft, titles, set())
    if before is None:
        return result[0]
    # Once more, since what the draft's names were recognized as can only take flags away.
    flags, _ = _compare(source, recipe, titles, before[1]) or result
    known = {flag.identity for flag in before[0]}
    return [flag._replace(origin="draft" if flag.identity in known else "later") for flag in flags]


## A saved recipe


@dataclass
class Audit:
    status: Status
    reason: Reason | None
    flags: list[Flag]
    content: str  # a hash of what the mark covers
    checked: bool = False

    @property
    def fingerprint(self) -> str:
        """Of the content and the flags, so either changing gives another."""
        return _hash([self.content, sorted(flag.identity for flag in self.flags)])


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def _read_source(row: RecipeImportRecord | None, directory: Path) -> Source | Reason:
    if row is None:
        return "typed"
    if not row.original_parts:
        return "no_original"
    if row.source == "photos":
        return "photos"
    text = source_text(directory, row)
    if text is None:
        return "missing_file"
    if row.source != "url":
        return Source(text.split("\n"))
    # At exactly this length it may not have been cut, but there's no telling.
    return "cut_off" if len(text) >= fetch.MAX_TEXT else read_page(text)


_LOAD = [
    selectinload(Recipe.steps),
    joinedload(Recipe.source_import).options(undefer(RecipeImportRecord.draft)),
    selectinload(Recipe.recipe_ingredients).options(
        selectinload(RecipeIngredient.ingredient).selectinload(Ingredient.aliases),
        selectinload(RecipeIngredient.preparation),
        selectinload(RecipeIngredient.measurement),
    ),
]


def audit(recipe: Recipe, imports_dir: Path) -> Audit:
    content = content_of(recipe)
    # Names and groups are left out, so a merge or another heading doesn't end a mark. Changing what goes in here ends them all.
    digest = _hash([[[str(line.amount), line.unit, line.note] for line in content.lines], content.steps])
    source = _read_source(recipe.source_import, imports_dir)
    if isinstance(source, str):
        return Audit("not_checkable", source, [], digest)
    kept = recipe.source_import.draft if recipe.source_import else None
    flags = compare(source, content, draft_content(RecipeDraft.model_validate(kept)) if kept else None)
    if flags is None:
        return Audit("not_checkable", "no_ingredients", [], digest)
    mark = recipe.checked
    checked = bool(flags and mark and mark["content"] == digest and {flag.identity for flag in flags} <= set(mark["flags"]))
    return Audit("flagged" if flags else "clean", None, flags, digest, checked)


def get_recipe(db: Session, recipe_id: int) -> Recipe | None:
    return db.scalar(select(Recipe).where(Recipe.id == recipe_id).options(*_LOAD).execution_options(populate_existing=True))


class CannotMarkError(Exception):
    """The recipe has no flags, or isn't what the user was shown."""


def mark(db: Session, recipe: Recipe, imports_dir: Path, fingerprint: str) -> Audit:
    result = audit(recipe, imports_dir)
    if not result.flags or result.fingerprint != fingerprint:
        raise CannotMarkError
    # What was compared, not the recipe as it is by the time this commits: an edit in between then ends the mark.
    recipe.checked = {"content": result.content, "flags": [flag.identity for flag in result.flags]}
    db.commit()
    result.checked = True
    return result


def unmark(db: Session, recipe: Recipe) -> None:
    recipe.checked = None
    db.commit()


def overview(db: Session, imports_dir: Path, cookbook_id: int | None = None) -> dict:
    """Every flagged recipe that isn't marked, by name, and how many are clean, marked and not checkable."""
    query = select(Recipe).options(*_LOAD, joinedload(Recipe.cookbook)).order_by(Recipe.name, Recipe.id)
    if cookbook_id is not None:
        query = query.where(Recipe.cookbook_id == cookbook_id)
    counts: Counter[str] = Counter()
    flagged = []
    # shortcut: compares every recipe on each call, timed in #257's PR; keep the results if the collection outgrows that.
    for recipe in db.scalars(query):
        result = audit(recipe, imports_dir)
        counts["checked" if result.checked else result.status] += 1
        if result.status == "flagged" and not result.checked and recipe.source_import:
            flagged.append(
                {
                    "id": recipe.id,
                    "name": recipe.name,
                    "cookbook": recipe.cookbook.name if recipe.cookbook else None,
                    "import_id": recipe.source_import.id,
                    "flag_count": len(result.flags),
                }
            )
    return {"flagged": flagged, **{status: counts[status] for status in ("clean", "checked", "not_checkable")}}
