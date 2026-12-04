"""Minimal Django project to run the tests on their own (`just test`). Inside
a project that already configured Django, its settings are used instead."""

import os

import django
from django.conf import settings

if not os.environ.get("DJANGO_SETTINGS_MODULE") and not settings.configured:
    settings.configure(
        SECRET_KEY="tests-only",
        INSTALLED_APPS=[
            "sites_conformes_rgaa",  # before "wagtail": overrides its rich text template
            "wagtail.embeds",
            "wagtail.sites",
            "wagtail.users",
            "wagtail.snippets",
            "wagtail.documents",
            "wagtail.images",
            "wagtail.search",
            "wagtail.admin",
            "wagtail",
            "modelcluster",
            "taggit",
            "django.contrib.auth",
            "django.contrib.contenttypes",
            "django.contrib.sessions",
            "django.contrib.messages",
            "django.contrib.staticfiles",
        ],
        TEMPLATES=[
            {"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}
        ],
        STATIC_URL="/static/",
        WAGTAILADMIN_BASE_URL="http://localhost",
        USE_TZ=True,
    )
    django.setup()
