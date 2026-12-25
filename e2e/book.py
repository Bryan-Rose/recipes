"""Writes a small cookbook EPUB to stdout, for `make e2e` to import with scripts.import_book.

The mock Claude reads each recipe line by line (name, measurement, ingredient, then steps), so the lines after those
start with a number: that is also what makes the importer count a piece as a recipe. It reads the pie's amount wrong.
"""

import io
import sys
import zipfile

from PIL import Image


def recipe(name: str, ingredients: list[str], page: int) -> str:
    lines = [name, *ingredients, *(f"{n} minutes: stir." for n in range(1, 5))]
    return f'<html><body><span id="page{page}"/>' + "".join(f"<p>{line}</p>" for line in lines) + '<img src="photo.png"/></body></html>'


photo = io.BytesIO()
Image.new("RGB", (600, 400), "tomato").save(photo, "PNG")
FILES = {
    "soup.xhtml": recipe("Book Soup", ["bookcup", "bookonion"], 21),
    "stew.xhtml": recipe("Book Stew", ["bookcup", "bookonions"], 23),
    "pie.xhtml": recipe("Book Pie", ["2 bookcup bookflour"], 25),
}
ITEMS = "".join(f'<item id="{name.removesuffix('.xhtml')}" href="{name}"/>' for name in FILES)

out = io.BytesIO()
with zipfile.ZipFile(out, "w") as book:
    book.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
    book.writestr(
        "book.opf",
        '<package xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>The E2E Cookbook</dc:title><dc:creator>Eda Tooey</dc:creator>'
        '<meta name="cover" content="photo"/><item id="photo" href="photo.png"/>'
        f'{ITEMS}<itemref idref="soup"/><itemref idref="stew"/><itemref idref="pie"/></package>',
    )
    book.writestr("photo.png", photo.getvalue())
    for name, page in FILES.items():
        book.writestr(name, page)
sys.stdout.buffer.write(out.getvalue())
