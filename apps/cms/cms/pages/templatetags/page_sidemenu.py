"""In-page side menu of a content page: its entries are the H2 titles of the rendered body.

H2s come from many blocks (rich text, multicolumns and accordions titles, stepper, recent
entries, raw HTML…), so the menu is built from the rendered HTML rather than from the
block values: whatever renders as an ``<h2>`` is listed, in order. H2s without an ``id``
get one (slug of their text, made unique); existing ids are kept. Only the H2 start tags
are rewritten, the rest of the HTML is returned byte for byte.
"""

from html.parser import HTMLParser

from django import template
from django.utils.safestring import mark_safe
from django.utils.text import slugify

register = template.Library()

STREAM_TEMPLATE = "sites_conformes_core/blocks/blocks_stream.html"

# Ids set by the page around the body (skiplinks targets, header, footer, this menu).
RESERVED_IDS = {
    "content",
    "footer",
    "header",
    "fr-navigation",
    "cmsfr-block-follow",
    "pfat-sidemenu-wrapper",
    "pfat-sidemenu-title",
}


class _H2Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.h2s = []
        self._current = None

    def handle_starttag(self, tag, attrs):
        attr_id = dict(attrs).get("id")
        if attr_id:
            self.ids.add(attr_id)
        if tag == "h2" and self._current is None:
            self._current = {
                "pos": self.getpos(),
                "id": attr_id,
                "text": [],
            }

    def handle_endtag(self, tag):
        if tag == "h2" and self._current is not None:
            self.h2s.append(self._current)
            self._current = None

    def handle_data(self, data):
        if self._current is not None:
            self._current["text"].append(data)


def _unique_id(text, taken):
    base = slugify(text)[:60].strip("-") or "section"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    taken.add(candidate)
    return candidate


def anchor_h2s(html):
    """Return ``(html, items)``: the HTML with an id on every H2, and the H2s in order as
    ``{"id", "text"}`` dicts. H2s with no text (decorative, empty) are left out of the menu."""
    parser = _H2Parser()
    parser.feed(html)
    parser.close()

    # HTMLParser.getpos() counts lines on "\n" only (not str.splitlines()' separators).
    line_starts = [0]
    for line in html.split("\n"):
        line_starts.append(line_starts[-1] + len(line) + 1)

    taken = parser.ids | RESERVED_IDS
    items, edits = [], []
    for h2 in parser.h2s:
        text = " ".join("".join(h2["text"]).split())
        if not text:
            continue
        if not (anchor := h2["id"]):
            anchor = _unique_id(text, taken)
            line, col = h2["pos"]
            start = line_starts[line - 1] + col
            # The start tag as written: "<h2" then its attributes, if any.
            edits.append((start + len("<h2"), f' id="{anchor}"'))
        items.append({"id": anchor, "text": text})

    for offset, insert in reversed(edits):
        html = html[:offset] + insert + html[offset:]
    return html, items


@register.simple_tag(takes_context=True)
def h2_sidemenu(context, stream):
    """Render ``stream`` like ``blocks_stream.html`` does and return ``{"body", "items"}``."""
    stream_template = context.template.engine.get_template(STREAM_TEMPLATE)
    with context.push(stream=stream):
        html = stream_template.render(context)
    html, items = anchor_h2s(html)
    return {"body": mark_safe(html), "items": items}
