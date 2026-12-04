"""Wrap decorative emoji in accessible markup, per the DSFR/RGAA pattern:
<span role="img" aria-hidden="true">emoji</span> so screen readers skip them
while sighted users still see the emoji.
"""

import emoji
from bs4 import BeautifulSoup, NavigableString

WRAPPER_CLASS = "sites-conformes-rgaa-emoji"


def _wrap_text_node(soup: BeautifulSoup, text_node: NavigableString) -> bool:
    """Replace a text node with a mix of text and emoji spans, in place.

    Returns True if the node contained at least one emoji (and was replaced).
    """
    matches = emoji.emoji_list(str(text_node))
    if not matches:
        return False

    text = str(text_node)
    new_nodes = []
    cursor = 0
    for match in matches:
        start, end = match["match_start"], match["match_end"]
        if start > cursor:
            new_nodes.append(NavigableString(text[cursor:start]))
        span = soup.new_tag("span", attrs={"role": "img", "aria-hidden": "true"})
        span["class"] = WRAPPER_CLASS
        span.string = text[start:end]
        new_nodes.append(span)
        cursor = end
    if cursor < len(text):
        new_nodes.append(NavigableString(text[cursor:]))

    text_node.replace_with(*new_nodes)
    return True


def wrap_emojis_in_html(html: str) -> tuple[str, bool]:
    """Wrap every decorative emoji found in `html`'s text nodes.

    Returns (new_html, changed). Idempotent: text nodes already inside a
    WRAPPER_CLASS span are left alone, so re-running on already-wrapped
    content is a no-op.
    """
    if not html or not emoji.emoji_count(html):
        return html, False

    soup = BeautifulSoup(html, "html.parser")
    changed = False

    for text_node in soup.find_all(string=True):
        parent_classes = text_node.parent.get("class") or []
        if WRAPPER_CLASS in parent_classes:
            continue
        if _wrap_text_node(soup, text_node):
            changed = True

    if not changed:
        return html, False
    return str(soup), True
