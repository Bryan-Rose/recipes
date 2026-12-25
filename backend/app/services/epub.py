"""Splits an EPUB cookbook into one piece per recipe, with each piece's page and photo. It never calls Claude."""

import hashlib
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from PIL import Image

LAYOUTS = ("toc", "file", "title")
SIDES = ("after", "before")  # where a photo between two recipes sits, seen from the recipe it shows

# Longer is an index, or front matter with a few amounts in it: the longest recipe in 30 books is well under this.
MAX_RECIPE_CHARS = 12_000
# Icons, rules and titles printed as pictures are smaller than this on their short side.
MIN_PHOTO_SIDE = 300
# A photo with less text than this after it, a caption at most, ends its piece: it may show the next recipe.
MAX_CAPTION_CHARS = 150
# A photo with less text than this before it opens its recipe (a title, a yield, the start of the headnote).
MAX_OPENING_CHARS = 400

# How an ingredient line starts; services/audit.py reads sources with it too.
INGREDIENT_LINE = re.compile(
    r"^(about |a |heaping |scant )?(\d|[¼½¾⅓⅔⅛⅜⅝⅞]|one |two |three |four |pinch |salt|kosher salt|juice of|zest of)", re.IGNORECASE
)


class EpubError(Exception):
    """The file isn't an EPUB this can read; the message says why."""


class _At(NamedTuple):
    """A place in the book: a file (by reading order) and how many parts of its text come before."""

    doc: int
    part: int


class _Photo(NamedTuple):
    path: str
    before: int  # characters of the piece's text before it
    caption: str | None  # what follows it, when that ends the piece


@dataclass
class Piece:
    number: int  # its place in the split, from 1
    title: str
    text: str
    html: str
    page: int | None
    photos: list[_Photo]  # the ones in the piece
    photo: str | None = None  # the path in the book of the one that shows the recipe

    @property
    def is_recipe(self) -> bool:
        amounts = sum(bool(INGREDIENT_LINE.match(line)) for line in self.text.split("\n"))
        return amounts >= 4 and len(self.text) <= MAX_RECIPE_CHARS


class _Doc(HTMLParser):
    """One file of the book: its text in parts, and which part each id, page marker, picture and title comes before."""

    _BLOCKS = frozenset(["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "td", "section", "table", "dt", "dd"])
    _HIDDEN = frozenset(("style", "script", "title"))

    def __init__(self, path: str, source: str):
        super().__init__()
        self.path, self.source = path, source
        self.parts: list[str] = []
        self.ids: dict[str, int] = {}
        self.pages: list[tuple[int, int, bool]] = []  # part, page number, whether it's surely a page
        self.pictures: list[tuple[int, str]] = []
        self.titles: list[int] = []
        self._offsets: list[int] = []  # where each part starts in the source
        self._lines = [0, *(match.end() for match in re.finditer("\n", source))]
        self._hidden = 0
        self.feed(source)
        self.close()
        self._add("\n")  # so a picture or marker that ends the file still comes before a part of it

    def _add(self, text: str) -> None:
        line, column = self.getpos()
        self.parts.append(text)
        self._offsets.append(self._lines[line - 1] + column)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        here = len(self.parts)
        for name in (values.get("id"), values.get("name")):
            if name:
                self.ids.setdefault(name, here)
        self._add_page(values, here)
        if tag in ("img", "image") and (src := values.get("src") or values.get("xlink:href") or values.get("href")):
            self.pictures.append((here, _resolve(self.path, src)[0]))
        if "recipe_title" in values.get("class", ""):
            self.titles.append(here)
        if tag in self._HIDDEN:
            self._hidden += 1
        if tag in self._BLOCKS:
            self._add("\n")

    def _add_page(self, values: dict[str, str], here: int) -> None:
        name = values.get("id") or values.get("name") or ""
        named = re.fullmatch(r"(page|pg|p)[-_]?(\d+)", name, re.IGNORECASE)
        marked = "pagebreak" in values.get("epub:type", "") or values.get("role") == "doc-pagebreak"
        number = values.get("title") or values.get("aria-label") or "" if marked else ""
        if marked and number.isdecimal():
            self.pages.append((here, int(number), True))
        elif named:
            self.pages.append((here, int(named[2]), marked or named[1].lower() != "p"))

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN and self._hidden:
            self._hidden -= 1
        if tag in self._BLOCKS:
            self._add("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._add(re.sub(r"\s+", " ", data))

    def html(self, start: int, end: int) -> str:
        offsets = [*self._offsets, len(self.source)]
        return self.source[0 if start == 0 else offsets[start] : offsets[end]]


def _resolve(base: str, href: str) -> tuple[str, str]:
    """A link in the file `base`, as a path in the book and an anchor ("" for none)."""
    path, _, anchor = href.partition("#")
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(path))) if path else base, unquote(anchor)


def _name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _same_title(caption: str, title: str) -> bool:
    """Whether one starts or contains the start of the other, ignoring case, punctuation and "&" for "and"."""
    a, b = (" ".join(re.findall(r"\w+", text.lower().replace("&", " and "))) for text in (caption, title))
    return bool(a and b) and (a[:15] in b or b[:15] in a)


class Book:
    def __init__(self, path: Path):
        data = path.read_bytes()
        self._photo_paths: dict[str, bool] = {}
        self.sha256 = hashlib.sha256(data).hexdigest()
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
            self._read_package()
        except (zipfile.BadZipFile, KeyError, ET.ParseError, StopIteration) as exc:
            raise EpubError(f"{path.name} isn't an EPUB this can read ({type(exc).__name__}: {exc})") from exc

    def _xml(self, path: str) -> ET.Element:
        return ET.fromstring(self._zip.read(path))

    def _read_package(self) -> None:
        opf = next(e.attrib["full-path"] for e in self._xml("META-INF/container.xml").iter() if _name(e) == "rootfile")
        package = list(self._xml(opf).iter())
        names = set(self._zip.namelist())

        def first(tag: str) -> str | None:
            return next((text for e in package if _name(e) == tag and (text := _text(e))), None)

        self.title, self.author = first("title"), first("creator")
        items = {e.attrib["id"]: e for e in package if _name(e) == "item"}
        paths = {key: _resolve(opf, e.attrib["href"])[0] for key, e in items.items()}

        cover = next((key for key, e in items.items() if "cover-image" in e.get("properties", "").split()), None)
        cover = cover or next((e.get("content") for e in package if _name(e) == "meta" and e.get("name") == "cover"), None)
        self.cover = paths.get(cover or "")

        order = [paths[e.attrib["idref"]] for e in package if _name(e) == "itemref" and e.get("idref") in paths]
        read = [path for path in dict.fromkeys(order) if path in names]
        self._docs = [_Doc(path, self._zip.read(path).decode("utf-8", "replace")) for path in read]

        pages = [(_At(number, part), page, sure) for number, doc in enumerate(self._docs) for part, page, sure in doc.pages]
        # An id like "p12" marks a page in some books and counts paragraphs in others, so it's read only when nothing better is.
        surely = any(sure for *_, sure in pages)
        self._pages = [(at, page) for at, page, sure in pages if sure == surely]

        navs = [paths[key] for key, e in items.items() if "nav" in e.get("properties", "").split() and paths[key] in names]
        ncxs = [paths[key] for key, e in items.items() if e.get("media-type") == "application/x-dtbncx+xml" and paths[key] in names]
        # Some books have both, one of them listing only the chapters.
        self._contents = max((*map(self._nav, navs), *map(self._ncx, ncxs)), key=len, default=[])

    def _nav(self, path: str) -> list[tuple[str, str]]:
        """The (label, link) entries of an EPUB 3 table of contents, links resolved to "path#anchor"."""
        lists = [e for e in self._xml(path).iter() if _name(e) == "nav" and any(k.endswith("type") and v == "toc" for k, v in e.items())]
        links = [e for nav in lists for e in nav.iter() if _name(e) == "a" and e.get("href")]
        return [(_text(e), "#".join(_resolve(path, e.attrib["href"]))) for e in links]

    def _ncx(self, path: str) -> list[tuple[str, str]]:
        """The same from an EPUB 2 one."""
        entries = []
        for point in (e for e in self._xml(path).iter() if _name(e) == "navPoint"):
            label = next(e for e in point if _name(e) == "navLabel")
            content = next(e for e in point if _name(e) == "content")
            entries.append((_text(label), "#".join(_resolve(path, content.attrib["src"]))))
        return entries

    def read(self, path: str) -> bytes | None:
        try:
            return self._zip.read(path)
        except KeyError:
            return None

    def _is_photo(self, path: str) -> bool:
        """Whether the picture can be read and is big enough to be a photo."""
        if path not in self._photo_paths:
            try:
                with Image.open(io.BytesIO(self.read(path) or b"")) as image:
                    self._photo_paths[path] = min(image.size) >= MIN_PHOTO_SIDE
            except OSError, ValueError, Image.DecompressionBombError:
                self._photo_paths[path] = False
        return self._photo_paths[path]

    def layout(self) -> str:
        """The table of contents, unless another layout finds far more recipes: then it lists only the chapters."""
        found = {layout: sum(piece.is_recipe for piece in self.split(layout)) for layout in LAYOUTS}
        best = max(LAYOUTS, key=lambda layout: found[layout])
        return best if found[best] > 1.5 * found["toc"] else "toc"

    def split(self, layout: str) -> list[Piece]:
        cuts = self._cuts(layout)
        ends = [*(start for start, _ in cuts[1:]), _At(len(self._docs), 0)]
        pieces = []
        for (start, label), end in zip(cuts, ends, strict=False):  # with no cuts, ends still has the book's end
            if layout == "title":
                # The last recipe of a chapter would run into the next one's opening.
                end = min(end, _At(start.doc + 1, 0))
            pieces.append(self._piece(len(pieces) + 1, label, start, end))
        return pieces

    def choose_photos(self, pieces: list[Piece], side: str) -> None:
        """Gives each recipe the photo that shows it.

        One that opens the recipe is its own, and one captioned with the next recipe's title is that recipe's. Books
        differ on any other photo between two recipes, so `side` says whether it comes after or before its recipe.
        """
        recipes: list[tuple[Piece, list[_Photo], list[_Photo]]] = []  # with the photos just before it and just after
        gap: list[_Photo] = []
        for piece in pieces:
            if not piece.text:
                gap += piece.photos
                continue
            # A new list: the one before stays with the recipe it follows. This one still grows until the next text.
            before, gap = gap, [photo for photo in piece.photos if photo.caption is not None]
            if piece.is_recipe:
                recipes.append((piece, before, gap))

        captioned = {id(piece): photo for piece, before, _ in recipes for photo in before if _same_title(photo.caption or "", piece.title)}
        taken = {photo.path for photo in captioned.values()}
        for piece, before, after in recipes:
            inside = [photo for photo in piece.photos if photo.caption is None]
            choices = [
                *(photo for photo in inside if photo.before < MAX_OPENING_CHARS),
                *([captioned[id(piece)]] if id(piece) in captioned else []),
                *(before[-1:] if side == "before" else (photo for photo in after if photo.path not in taken)),
                *inside,
            ]
            piece.photo = choices[0].path if choices else None

    def _cuts(self, layout: str) -> list[tuple[_At, str]]:
        """Where each piece starts, in reading order, with its title if the layout knows it."""
        if layout == "file":
            return [(_At(number, 0), "") for number in range(len(self._docs))]
        if layout == "title":
            return [(_At(number, part), "") for number, doc in enumerate(self._docs) for part in doc.titles]
        numbers = {doc.path: number for number, doc in enumerate(self._docs)}
        cuts: dict[_At, str] = {}
        for label, link in self._contents:
            path, _, anchor = link.partition("#")
            if (number := numbers.get(path)) is not None:
                cuts.setdefault(_At(number, self._docs[number].ids.get(anchor, 0)), label)
        return sorted(cuts.items())

    def _piece(self, number: int, label: str, start: _At, end: _At) -> Piece:
        text, html, pictures = "", "", []
        for index in range(start.doc, min(end.doc + 1, len(self._docs))):
            doc = self._docs[index]
            first, last = start.part if index == start.doc else 0, end.part if index == end.doc else len(doc.parts)
            for part, path in doc.pictures:
                if first <= part < last and self._is_photo(path):
                    pictures.append((path, len(text) + len("".join(doc.parts[first:part]))))
            text += "".join(doc.parts[first:last]) + "\n"
            html += doc.html(first, last)
        photos = []
        for path, at in pictures:
            before, after = " ".join(text[:at].split()), " ".join(text[at:].split())
            photos.append(_Photo(path, len(before), after if len(after) < MAX_CAPTION_CHARS else None))
        lines = [line for raw in text.split("\n") if (line := raw.strip())]
        title = label or (lines[0] if lines else "")
        # Some books print each title as a picture, so only the table of contents has it as text.
        if lines and not _same_title(title, " ".join(lines[:4])):
            lines.insert(0, title)
        return Piece(number, title, "\n".join(lines), html, self._page(start), photos)

    def _page(self, start: _At) -> int | None:
        """The last page marked up to the end of the piece's first line: a marker may come just after the title starts."""
        parts = self._docs[start.doc].parts
        end, started = start.part, False
        while end < len(parts) and not (started and parts[end] == "\n"):
            started = started or bool(parts[end].strip())
            end += 1
        return next((number for at, number in reversed(self._pages) if at <= _At(start.doc, end)), None)
