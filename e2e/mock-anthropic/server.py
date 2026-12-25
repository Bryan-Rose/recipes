"""A stand-in for the Claude Messages API, for e2e only.

It "parses" the pasted recipe by line: name, measurement, ingredient, then one
step per remaining line. So a test controls every name and can keep them unique.
A second line such as "2 cups flour" gives the measurement and ingredient by itself, but the amount is always 1 1/2: a
reading mistake for the check to find.
Lines starting "@author ", "@group " or "@note " are taken out first and
fill those fields (the group and note go on the ingredient line).
Photos can't be read that way, so they give a fixed recipe with one step per photo.

It also serves a recipe web page for URL import: GET /page?text=... returns the
text, one paragraph per line, with no schema.org data, so the backend sends
Claude the page's text and the line parsing above applies. Its og:image is
GET /picture.png, a tiny PNG.
"""

import base64
import html
import json
import re
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# A 2×1 PNG, the same as e2e/tests/helpers.ts.
PICTURE = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+KAAAADklEQVR4nGP4z8AAQv8BD/kD/YURmXYAAAAASUVORK5CYII=")


TAGGED = ("author", "group", "note")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/picture.png":
            data, kind = PICTURE, "image/png"
        else:
            lines = parse_qs(url.query)["text"][0].splitlines()
            body = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
            head = '<meta property="og:image" content="/picture.png">'
            data, kind = f"<!doctype html><html><head>{head}</head><body>{body}</body></html>".encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["messages"][0]["content"]
        fields = {key: [] for key in TAGGED}
        if isinstance(prompt, list):
            pages = sum(block["type"] == "image" for block in prompt)
            name, measurement, ingredient = "Photographed Stew", "whole", "onion"
            steps = [f"Step from photo {n}." for n in range(1, pages + 1)]
        else:
            lines = re.search(r"<recipe>\n(.*)\n</recipe>", prompt, re.S).group(1).splitlines()
            fields = {key: [line.split(" ", 1)[1] for line in lines if line.startswith(f"@{key} ")] for key in TAGGED}
            name, *rest = [line for line in lines if not line.startswith("@")]
            if amount := re.fullmatch(r"\d+ (\S+) (.+)", rest[0]):
                measurement, ingredient, steps = amount[1], amount[2], rest[1:]
            else:
                measurement, ingredient, *steps = rest
        draft = {
            "name": name,
            "servings": 2,
            "active_cook_time": 10,
            "inactive_cook_time": None,
            "notes": "Imported by the mock.",
            "author": next(iter(fields["author"]), None),
            "ingredients": [
                {
                    "amount_numerator": 3,
                    "amount_denominator": 2,
                    "measurement": measurement,
                    "ingredient": ingredient,
                    "preparation": None,
                    "group": next(iter(fields["group"]), None),
                    "note": next(iter(fields["note"]), None),
                }
            ],
            "requirements": [],
            "steps": steps,
        }
        reply = {
            "id": "msg_mock",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(draft)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


ThreadingHTTPServer(("", 8080), Handler).serve_forever()
