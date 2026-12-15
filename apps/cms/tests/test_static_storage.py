import json
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from sites_conformes.core.widgets import DsfrIconPickerWidget

from cms.storage import StaticFilesStorage

PICKER = "django-dsfr/icon-picker/assets/js/universal-icon-picker.min.js"


def storage(tmp_path):
    """The production storage, on a manifest that hashes the picker and one stylesheet."""
    paths = {
        PICKER: PICKER.replace(".min.js", ".min.3cf187759361.js"),
        "css/site.css": "css/site.6f4f7c0eb16f.css",
    }
    (tmp_path / "staticfiles.json").write_text(json.dumps({"version": "1.1", "paths": paths}))
    return StaticFilesStorage(location=tmp_path, base_url="/static/")


def assets_url(script_url):
    """The URL of the picker's assets, as its own script derives it from its URL."""
    source = Path(finders.find(PICKER)).read_text()
    pattern = re.search(r"currentScript\.src\.replace\(/(.+?)/gm", source).group(1)
    return re.sub(pattern, "", script_url, flags=re.MULTILINE)


def test_production_uses_this_storage(settings):
    assert settings.STORAGES["staticfiles"]["BACKEND"] == "cms.storage.StaticFilesStorage"


def test_the_icon_picker_finds_its_assets(tmp_path):
    url = storage(tmp_path).url(PICKER)

    assert url == "/static/" + PICKER
    assert assets_url(url) == "/static/django-dsfr/icon-picker/assets/"


def test_a_hashed_name_would_lose_them():
    hashed = "/static/" + PICKER.replace(".min.js", ".min.3cf187759361.js")

    assert not assets_url(hashed).endswith("/assets/")


def test_other_files_stay_hashed(tmp_path):
    assert storage(tmp_path).url("css/site.css") == "/static/css/site.6f4f7c0eb16f.css"


def test_the_icon_picker_gets_the_urls_of_its_images(settings):
    # No collectstatic in the tests: the manifest storage would find no file.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }

    html = DsfrIconPickerWidget().render("icon_class", "", attrs={"id": "id_icon_class"})

    for image in ("xmark-solid", "magnifying-glass-solid", "star-of-life-solid"):
        assert f"'/static/django-dsfr/icon-picker/assets/images/{image}.svg'" in html
