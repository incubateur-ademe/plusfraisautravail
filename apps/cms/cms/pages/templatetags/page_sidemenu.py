"""In-page side menu of a content page: its entries are the H2 titles of the rendered body.

H2s come from many blocks (rich text, multicolumns and accordions titles, stepper, recent
entries, raw HTML…), so the menu is built from the rendered HTML rather than from the
block values: whatever renders as an ``<h2>`` is listed, in order. H2s without an ``id``
get one (slug of their text, made unique); existing ids are kept. Only the H2 start tags
are rewritten, the rest of the HTML is returned byte for byte.
"""

import re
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


# Elements that have no end tag: they never stay open inside an H2.
VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}

# An attribute in a start tag, as HTMLParser reads it (its attrfind_tolerant, simplified).
ATTR_RE = re.compile(r"""[\s/]*([^\s/>=][^\s/>=]*)(\s*=\s*('[^']*'|"[^"]*"|[^\s>]*))?""")


class _H2Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.h2s = []
        self._current = None
        self._open = []  # elements opened inside the current H2

    def _close_h2(self):
        self.h2s.append(self._current)
        self._current = None
        self._open = []

    def handle_starttag(self, tag, attrs):
        attr_id = dict(attrs).get("id")
        if attr_id:
            self.ids.add(attr_id)
        if self._current is not None:
            if tag in HEADINGS:
                # Like browsers: a heading closes the H2 left open before it.
                self._close_h2()
            elif tag not in VOID_ELEMENTS:
                self._open.append(tag)
        if tag == "h2" and self._current is None:
            self._current = {
                "pos": self.getpos(),
                "start_tag": self.get_starttag_text(),
                "has_id_attr": any(name == "id" for name, _ in attrs),
                "id": attr_id,
                "text": [],
            }

    def handle_startendtag(self, tag, attrs):
        # <br/>, <h2/>…: nothing stays open. A self-closed <h2/> is no title.
        attr_id = dict(attrs).get("id")
        if attr_id:
            self.ids.add(attr_id)
        if self._current is not None and tag in HEADINGS:
            self._close_h2()

    def handle_endtag(self, tag):
        if self._current is None:
            return
        if tag == "h2":
            self._close_h2()
        elif tag in self._open:
            # Closes an element opened inside the H2 (and any left open in it).
            del self._open[len(self._open) - 1 - self._open[::-1].index(tag) :]
        else:
            # Closes an element around the H2 (<div><h2>…</div>): like browsers, the H2
            # ends there.
            self._close_h2()

    def handle_data(self, data):
        if self._current is not None:
            self._current["text"].append(data)

    def close(self):
        super().close()
        if self._current is not None:
            self._close_h2()


def _unique_id(text, taken):
    base = slugify(text)[:60].strip("-") or "section"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    taken.add(candidate)
    return candidate


def _with_id(start_tag, anchor):
    """``start_tag`` (``<h2 …>`` as written) with ``id="anchor"`` added first, and any
    id attribute it had (empty or valueless, ``<h2 id="">``, ``<h2 id>``) dropped."""
    name, rest = start_tag[: len("<h2")], start_tag[len("<h2") :]
    attrs = rest.removesuffix(">").removesuffix("/")
    end = rest[len(attrs) :]
    kept = "".join(m.group(0) for m in ATTR_RE.finditer(attrs) if m.group(1).lower() != "id")
    return f'{name} id="{anchor}"{kept}{end}'


def anchor_h2s(html):
    """Return ``(html, items)``: the HTML with an id on every H2, and the H2s in order as
    ``{"id", "text"}`` dicts. H2s with no text (decorative, empty) are left out of the menu."""
    parser = _H2Parser()
    parser.feed(html)
    parser.close()

    # HTMLParser.getpos() counts lines on "\n" only (not str.splitlines()' separators).
    line_starts = [0] + [m.end() for m in re.finditer("\n", html)]

    taken = parser.ids | RESERVED_IDS
    items, parts, done = [], [], 0
    for h2 in parser.h2s:
        text = " ".join("".join(h2["text"]).split())
        if not text:
            continue
        if not (anchor := h2["id"]):
            anchor = _unique_id(text, taken)
            line, col = h2["pos"]
            start = line_starts[line - 1] + col
            start_tag = h2["start_tag"]
            if h2["has_id_attr"]:
                # <h2 id=""> or <h2 id>: replace that attribute rather than add a second.
                new_tag = _with_id(start_tag, anchor)
            else:
                new_tag = f'{start_tag[: len("<h2")]} id="{anchor}"{start_tag[len("<h2") :]}'
            # Edits come in document order: copy the HTML once, in slices.
            parts += [html[done:start], new_tag]
            done = start + len(start_tag)
        items.append({"id": anchor, "text": text})

    parts.append(html[done:])
    return "".join(parts), items


@register.simple_tag(takes_context=True)
def h2_sidemenu(context, stream):
    """Render ``stream`` like ``blocks_stream.html`` does and return ``{"body", "items"}``."""
    stream_template = context.template.engine.get_template(STREAM_TEMPLATE)
    with context.push(stream=stream):
        html = stream_template.render(context)
    html, items = anchor_h2s(html)
    return {"body": mark_safe(html), "items": items}
