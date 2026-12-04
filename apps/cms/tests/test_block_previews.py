from django.template.loader import get_template
from django.urls import reverse
from sites_conformes.core.blocks import STREAMFIELD_COMMON_BLOCKS


def test_block_preview_template_comes_from_sites_conformes():
    # "sites_conformes" has to stay before "wagtail" in INSTALLED_APPS
    origin = get_template("wagtailcore/shared/block_preview.html").origin.name

    assert "/sites_conformes/templates/" in origin


def test_header_and_footer_overrides_still_win_over_sites_conformes():
    footer = get_template("sites_conformes_core/blocks/footer.html").origin.name
    header = get_template("sites_conformes_core/blocks/header.html").origin.name

    assert "sites_conformes_footer_partners" in footer
    assert "sites_conformes_header_logo" in header


def test_block_picker_previews_a_block_with_the_site_styles(admin_client, settings):
    # No collectstatic in the tests: the manifest storage of production would not find the files
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    alert = dict(STREAMFIELD_COMMON_BLOCKS)["alert"]

    url = reverse("wagtailadmin_block_preview")
    response = admin_client.get(url, {"id": alert.definition_prefix})

    assert alert.is_previewable
    assert response.status_code == 200
    assert b"fr-alert" in response.content
    assert b"dsfr.min.css" in response.content
