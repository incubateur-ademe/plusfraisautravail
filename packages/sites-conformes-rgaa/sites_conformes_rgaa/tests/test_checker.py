"""The editor's accessibility checker runs the RGAA rules and flags bare emojis."""

from django.test import RequestFactory
from wagtail.admin.userbar import AdminItem, ContentCheckerItem, apply_userbar_hooks

from sites_conformes_rgaa.wagtail_hooks import RgaaContentCheckerItem


def checker_after_hooks(in_editor=False):
    items = [AdminItem(), ContentCheckerItem(in_editor=in_editor)]
    apply_userbar_hooks(RequestFactory().get("/"), items, None)
    return items[1]


def test_the_default_checker_is_replaced_and_keeps_its_editor_mode():
    checker = checker_after_hooks(in_editor=True)

    assert isinstance(checker, RgaaContentCheckerItem)
    assert checker.in_editor is True


def test_checker_runs_the_rgaa_rules_and_keeps_wagtail_best_practices():
    options = checker_after_hooks().get_axe_options(None)

    assert options["runOnly"] == ["RGAAv4"]
    # Rules without the RGAA tag only run when enabled one by one.
    assert {
        "heading-order",
        "empty-heading",
        "empty-table-header",
        "alt-text-quality",
        "empty-meta-description",
        "emoji-hidden",
    } == {rule_id for rule_id, option in options["rules"].items() if option == {"enabled": True}}


def test_checker_declares_the_emoji_rule_its_check_and_its_script():
    checker = checker_after_hooks()
    spec = checker.get_axe_spec(None)

    rule = next(rule for rule in spec["rules"] if rule["id"] == "emoji-hidden")
    assert rule["enabled"] is True
    assert rule["any"] == ["check-emoji-hidden"]
    assert {"id": "check-emoji-hidden"} in spec["checks"]
    assert "emoji-hidden" in checker.get_axe_messages(None)
    assert checker.media._js == ["sites_conformes_rgaa/emoji_check.js"]


def test_wagtail_own_rules_are_kept():
    spec = checker_after_hooks().get_axe_spec(None)

    assert {"alt-text-quality", "empty-meta-description"} <= {rule["id"] for rule in spec["rules"]}
