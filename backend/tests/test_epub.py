import io
import zipfile
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path

import pytest
from PIL import Image

from app.services import epub
from app.services.epub import Book, EpubError


def picture(width: int = 400, height: int = 300, kind: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(out, kind)
    return out.getvalue()


def recipe_html(title: str, amounts: int = 4, extra: str = "") -> str:
    lines = "".join(f"<p>{n} cups item {n}</p>" for n in range(1, amounts + 1))
    return f"<h1>{title}</h1>{lines}<p>Cook it.</p>{extra}"


def make_epub(
    path: Path,
    files: Mapping[str, str | bytes],
    contents: Sequence[tuple[str, str]] = (),
    *,
    ncx: list[tuple[str, str]] | None = None,
    title: str = "Dinner",
    author: str | None = "Ana Roux",
    cover: str | None = None,
    unlisted: tuple[str, ...] = (),
) -> Path:
    """An EPUB of these files in OEBPS/, in reading order; contents are (label, link) entries of its table of contents."""
    package = [f"<dc:title>{title}</dc:title>", f"<dc:creator>{author}</dc:creator>" if author else ""]
    items, spine = [], []
    for number, name in enumerate([*files, *unlisted]):
        properties = ' properties="cover-image"' if name == cover else ""
        items.append(f'<item id="f{number}" href="{name.replace(" ", "%20")}"{properties}/>')
        if name.endswith(".xhtml"):
            spine.append(f'<itemref idref="f{number}"/>')
    links = "".join(f'<li><a href="{link}">{escape(label)}</a></li>' for label, link in contents)
    points = "".join(
        f'<navPoint><navLabel><text>{escape(label)}</text></navLabel><content src="{link}"/></navPoint>' for label, link in ncx or []
    )
    with zipfile.ZipFile(path, "w") as book:
        book.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/book.opf"/></rootfiles></container>')
        book.writestr(
            "OEBPS/book.opf",
            f'<package xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata>{"".join(package)}</metadata><manifest>'
            '<item id="nav" href="nav.xhtml" properties="nav"/><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            f"{''.join(items)}</manifest><spine>{''.join(spine)}</spine></package>",
        )
        nav = f'<html xmlns:epub="http://www.idpf.org/2007/ops"><nav epub:type="toc"><ol>{links}</ol></nav></html>'
        book.writestr("OEBPS/nav.xhtml", nav)
        book.writestr("OEBPS/toc.ncx", f"<ncx><navMap>{points}</navMap></ncx>")
        for name, data in files.items():
            if isinstance(data, str):
                data = f"<html><head><title>Not text</title><style>p {{}}</style></head><body>{data}</body></html>"
            book.writestr(f"OEBPS/{name}", data)
    return path


def recipes(book: Book, layout: str | None = None, side: str = "after") -> list[epub.Piece]:
    pieces = book.split(layout or book.layout())
    book.choose_photos(pieces, side)
    return [piece for piece in pieces if piece.is_recipe]


def test_reads_the_title_author_and_cover(tmp_path: Path):
    path = make_epub(tmp_path / "b.epub", {"cover.png": b"picture", "a.xhtml": "<p>Hi</p>"}, cover="cover.png")
    book = Book(path)
    assert (book.title, book.author) == ("Dinner", "Ana Roux")
    assert book.cover and book.read(book.cover) == b"picture"
    assert book.read("OEBPS/nope.png") is None
    assert len(book.sha256) == 64


@pytest.mark.parametrize("data", [b"not a zip", None])
def test_refuses_a_file_that_is_no_epub(tmp_path: Path, data: bytes | None):
    path = tmp_path / "b.epub"
    if data is None:
        zipfile.ZipFile(path, "w").close()  # a zip without a package
    else:
        path.write_bytes(data)
    with pytest.raises(EpubError, match=r"b\.epub isn't an EPUB"):
        Book(path)


## Layouts


def test_splits_by_the_table_of_contents(tmp_path: Path):
    """Entries that point inside a file, one spanning two files, and the front matter and index left out."""
    index = "<h1>Index</h1>" + "<p>1 egg, 12</p>" * 2000
    files = {
        "intro.xhtml": "<h1>Welcome</h1><p>I love food.</p>",
        "c1.xhtml": f'<div id="r1">{recipe_html("Soup")}</div><div id="r2">{recipe_html("Stew")}</div>',
        "c1b.xhtml": "<p>Stew keeps well.</p>",
        "index.xhtml": index,
    }
    contents = [("Welcome", "intro.xhtml"), ("Soup", "c1.xhtml#r1"), ("Stew", "c1.xhtml#r2"), ("Index", "index.xhtml")]
    book = Book(make_epub(tmp_path / "b.epub", files, contents))
    assert book.layout() == "toc"
    assert [(p.number, p.title, p.is_recipe) for p in book.split("toc")] == [
        (1, "Welcome", False),
        (2, "Soup", True),
        (3, "Stew", True),
        (4, "Index", False),
    ]
    soup, stew = recipes(book)
    assert soup.text == "Soup\n1 cups item 1\n2 cups item 2\n3 cups item 3\n4 cups item 4\nCook it."
    assert "Not text" not in soup.text
    assert '<div id="r1"><h1>Soup</h1>' in soup.html and "Stew" not in soup.html
    assert stew.text.endswith("Stew keeps well.") and "Soup" not in stew.text
    assert stew.html.startswith('<div id="r2"><h1>Stew</h1>')


def test_uses_the_fuller_table_of_contents(tmp_path: Path):
    """An EPUB 2 one beside a shorter EPUB 3 one; its encoded link names a file with a space."""
    files = {"a b.xhtml": recipe_html("Soup"), "c.xhtml": recipe_html("Stew")}
    book = Book(make_epub(tmp_path / "b.epub", files, [("All", "a%20b.xhtml")], ncx=[("Soup", "a%20b.xhtml"), ("Stew", "c.xhtml")]))
    assert [p.title for p in book.split("toc")] == ["Soup", "Stew"]


def test_ignores_files_the_book_lists_but_lacks(tmp_path: Path):
    files = {"a.xhtml": recipe_html("Soup")}
    book = Book(make_epub(tmp_path / "b.epub", files, [("Gone", "gone.xhtml"), ("Soup", "a.xhtml")], unlisted=("gone.xhtml",)))
    assert [p.title for p in book.split("toc")] == ["Soup"]


def test_splits_by_file_when_the_contents_list_only_chapters(tmp_path: Path):
    files = {"c1.xhtml": "<h1>Soups</h1>", **{f"r{n}.xhtml": recipe_html(f"Soup {n}") for n in range(3)}}
    book = Book(make_epub(tmp_path / "b.epub", files, [("Soups", "c1.xhtml")]))
    assert book.layout() == "file"
    assert [p.title for p in recipes(book)] == ["Soup 0", "Soup 1", "Soup 2"]


def test_splits_by_title_elements_and_ends_with_the_file(tmp_path: Path):
    def titled(name: str) -> str:
        return f'<div class="recipe_title">{name}</div>{recipe_html("by me")}'

    files = {
        "c1.xhtml": titled("Soup") + titled("Stew"),
        "c2.xhtml": "<h1>Desserts</h1><p>Sweet things.</p>" + titled("Cake") + titled("Pie"),
    }
    book = Book(make_epub(tmp_path / "b.epub", files, [("Mains", "c1.xhtml"), ("Desserts", "c2.xhtml")]))
    assert book.layout() == "title"
    assert [p.title for p in recipes(book)] == ["Soup", "Stew", "Cake", "Pie"]
    assert "Sweet things" not in recipes(book)[1].text


@pytest.mark.parametrize(
    ("line", "counts"),
    [
        *[(line, True) for line in ("½ cup milk", "2garlic cloves", "Pinch of salt", "Kosher salt", "Juice of 1 lemon", "About 3 eggs")],
        *[(line, False) for line in ("Onions", "Serve with 2 eggs", "In a pan, heat the oil")],
    ],
)
def test_what_an_ingredient_line_starts_with(line: str, counts: bool):
    piece = epub.Piece(1, "Soup", f"Soup\n1 cup a\n2 cups b\n3 cups c\n{line}", "", None, [])
    assert piece.is_recipe is counts


def test_a_long_piece_is_no_recipe():
    amounts = "1 cup a\n" * 4
    assert epub.Piece(1, "Soup", amounts + "x" * (12_000 - len(amounts)), "", None, []).is_recipe
    assert not epub.Piece(1, "Soup", amounts + "x" * (12_001 - len(amounts)), "", None, []).is_recipe


def test_adds_a_title_the_book_prints_as_a_picture(tmp_path: Path):
    contents = [("Soup & Bread", "a.xhtml"), ("Fish and Chips", "b.xhtml")]
    files = {"a.xhtml": recipe_html('<img src="t.png" alt=""/>'), "b.xhtml": recipe_html("FISH &amp; CHIPS")}
    soup, fish = recipes(Book(make_epub(tmp_path / "b.epub", files, contents)))
    assert soup.text.startswith("Soup & Bread\n1 cups")
    assert fish.text.startswith("FISH & CHIPS\n1 cups")


## Pages


@pytest.mark.parametrize(
    ("before", "in_title", "after", "page"),
    [
        ('<a id="page42"></a>', "", '<a id="page43"></a>', 42),
        ('<a id="page-41"></a>', '<span role="doc-pagebreak" title="42"></span>', "", 42),
        ('<span epub:type="pagebreak" id="pg_42"/>', "", "", 42),
        ('<p id="p42">x</p>', "", "", 42),  # nothing better in the book
        ('<a id="page42"></a>', '<b id="p7"></b>', "", 42),  # p7 is a paragraph
        ("", "", "", None),
        ("", "", '<a id="page43"></a>', None),
    ],
)
def test_the_page_is_the_one_the_title_is_on(tmp_path: Path, before: str, in_title: str, after: str, page: int | None):
    files = {"a.xhtml": f"<p>Intro</p>{before}<div id='r'>{recipe_html(f'Soup{in_title}', extra=after)}</div>"}
    book = Book(make_epub(tmp_path / "b.epub", files, [("Intro", "a.xhtml"), ("Soup", "a.xhtml#r")]))
    assert [p.page for p in recipes(book)] == [page]


## Photos


def chosen(tmp_path: Path, files: Mapping[str, str | bytes], side: str = "after") -> list[str | None]:
    """Each recipe's photo; every file is a table of contents entry."""
    contents = [(name.removesuffix(".xhtml"), name) for name in files if name.endswith(".xhtml")]
    pictures = {f"{name}.png": picture() for name in ("one", "two", "three")}
    book = Book(make_epub(tmp_path / "b.epub", {**files, **pictures}, contents))
    return [piece.photo and piece.photo.removeprefix("OEBPS/") for piece in recipes(book, "file", side)]


LONG = f"<p>{'Stir. ' * 100}</p>"


def test_the_opening_photo_is_the_recipes_own(tmp_path: Path):
    opening = '<h1>Soup</h1><img src="one.png"/>' + recipe_html("by me", extra=f'{LONG}<img src="two.png"/>{LONG}')
    for side in epub.SIDES:
        assert chosen(tmp_path, {"p.xhtml": '<img src="three.png"/>', "a.xhtml": opening}, side) == ["one.png"]


def test_a_photo_inside_the_recipe_when_nothing_else(tmp_path: Path):
    inside = recipe_html("Soup", extra=f'{LONG}<img src="two.png"/>{LONG}')
    assert chosen(tmp_path, {"a.xhtml": inside}) == ["two.png"]


@pytest.mark.parametrize("own_file", [True, False])
def test_a_photo_between_two_recipes_goes_to_the_side_given(tmp_path: Path, own_file: bool):
    image = '<img src="one.png"/>'
    files = (
        {"a.xhtml": recipe_html("Soup"), "p.xhtml": image, "b.xhtml": recipe_html("Stew")}
        if own_file
        else {"a.xhtml": recipe_html("Soup", extra=LONG + image), "b.xhtml": recipe_html("Stew")}
    )
    assert chosen(tmp_path, files, "after") == ["one.png", None]
    assert chosen(tmp_path, files, "before") == [None, "one.png"]


def test_a_photo_captioned_with_the_next_recipe_is_its(tmp_path: Path):
    files = {
        "a.xhtml": recipe_html("Soup", extra=f'{LONG}<img src="one.png"/><p>Beef Stew</p>'),
        "b.xhtml": recipe_html("BEEF STEW"),
    }
    assert chosen(tmp_path, files, "after") == [None, "one.png"]


def test_a_photo_past_other_text_belongs_to_neither(tmp_path: Path):
    files = {
        "a.xhtml": recipe_html("Soup"),
        "c.xhtml": f'{LONG}<img src="one.png"/>{LONG}',
        "b.xhtml": recipe_html("Stew"),
    }
    for side in epub.SIDES:
        assert chosen(tmp_path, files, side) == [None, None]


def test_small_broken_and_missing_pictures_are_no_photos(tmp_path: Path):
    images = "".join(f'<img src="{name}"/>' for name in ("icon.png", "broken.png", "missing.png"))
    files = {
        "a.xhtml": recipe_html("Soup", extra=images),
        "icon.png": picture(1000, 299),
        "broken.png": b"\x89PNG broken",
    }
    assert chosen(tmp_path, files) == [None]
