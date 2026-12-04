from django.forms import Media
from wagtail import hooks
from wagtail.admin.userbar import ContentCheckerItem

_CUSTOM_RULES = [
    *ContentCheckerItem.axe_custom_rules,
    {
        "id": "emoji-hidden",
        "impact": "moderate",
        "selector": "body *",
        "tags": ["best-practice"],
        "any": ["check-emoji-hidden"],
        "enabled": True,
    },
]
# Wagtail's default best-practice rules, which carry no RGAA tag.
_BEST_PRACTICES = ["empty-heading", "empty-table-header", "heading-order"]


class RgaaContentCheckerItem(ContentCheckerItem):
    """Wagtail's content checker, running every axe rule mapped to an RGAA test
    plus a check for emojis that screen readers would read out."""

    # Tags and rule ids cannot be mixed here: the rules below come on top.
    axe_run_only = ["RGAAv4"]

    # Without it, axe drops every rule that lacks the tag above, the custom
    # ones included.
    axe_rules = {
        rule_id: {"enabled": True}
        for rule_id in [*_BEST_PRACTICES, *(rule["id"] for rule in _CUSTOM_RULES)]
    }

    axe_custom_rules = _CUSTOM_RULES

    # Evaluated by static/sites_conformes_rgaa/emoji_check.js.
    axe_custom_checks = [*ContentCheckerItem.axe_custom_checks, {"id": "check-emoji-hidden"}]

    # ponytail: French only, like the sites this package is made for. Move to
    # gettext with a locale/ directory if another language is ever needed.
    axe_messages = {
        **ContentCheckerItem.axe_messages,
        "emoji-hidden": {
            "error_name": "Emoji lu par les lecteurs d’écran",
            "help_text": "Retirez-le de ce titre ou libellé, ou placez-le dans un texte riche",
        },
    }

    @property
    def media(self):
        return Media(js=["sites_conformes_rgaa/emoji_check.js"])


@hooks.register("construct_wagtail_userbar")
def use_rgaa_content_checker(request, items, page):
    items[:] = [
        RgaaContentCheckerItem(in_editor=item.in_editor)
        if isinstance(item, ContentCheckerItem)
        else item
        for item in items
    ]
