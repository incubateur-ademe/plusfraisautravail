"""sites-conformes-rgaa is wired in: its tests live in its own repository."""

from wagtail.admin.userbar import ContentCheckerItem, apply_userbar_hooks
from wagtail.rich_text import RichText


def test_rich_text_emojis_are_hidden_from_screen_readers():
    # Needs "sites_conformes_rgaa" before "wagtail" in INSTALLED_APPS.
    html = str(RichText("<p>✅ Création de fraîcheur</p>"))

    assert 'aria-hidden="true" class="sites-conformes-rgaa-emoji" role="img">✅</span>' in html


def test_content_checker_runs_the_rgaa_rules():
    items = [ContentCheckerItem()]

    apply_userbar_hooks(None, items, None)

    assert items[0].get_axe_options(None)["runOnly"] == ["RGAAv4"]
