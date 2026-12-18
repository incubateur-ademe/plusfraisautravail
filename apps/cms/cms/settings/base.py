import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
import sentry_sdk
from dotenv import load_dotenv
from sentry_sdk.integrations.django import DjangoIntegration

load_dotenv()

PROJECT_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = PROJECT_DIR.parent

# Cache-Control header applied to media served/uploaded via S3.
# Ported from sites-conformes PR #537 (not yet released upstream).
# 1 day, not 1 year+immutable: Wagtail can overwrite an existing image's file
# in place on re-upload without changing its filename, so a very long-lived
# immutable cache risks serving stale content after an editor swaps an image.
MEDIA_CACHE_CONTROL = os.environ.get("MEDIA_CACHE_CONTROL", "public, max-age=86400")

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = json.loads(os.environ.get("ALLOWED_HOSTS", "[]"))
# Matches upstream sites-conformes' default (opt-in via env var, not
# force-enabled) - Scaleway's proxy layer hasn't been confirmed to set
# X-Forwarded-Host correctly, so don't trust it until verified.
USE_X_FORWARDED_HOST = os.environ.get("USE_X_FORWARDED_HOST", "false").lower() == "true"

# sites_conformes' {% root_url %} tag reads this directly (defaults to Django's
# None when unset), so header/footer home links rendered "None/" without it.
FORCE_SCRIPT_NAME = ""

INSTALLED_APPS = [
    # Before "wagtail": overrides its wagtailcore/shared/richtext.html, to wrap
    # the emojis of every rich text when it is rendered.
    "sites_conformes_rgaa",
    # Override sites_conformes_core/blocks/footer.html, header.html and base.html - must
    # come before "sites_conformes" (which ships those same template paths) so Django's
    # app_directories loader (first INSTALLED_APPS match wins) picks these templates
    # over the upstream ones.
    "sites_conformes_footer_partners",
    "sites_conformes_header_logo",
    "sites_conformes_posthog",
    # Before "wagtail": the package overrides Wagtail's wagtailcore/shared/block_preview.html
    # (block previews in the block picker). The package doc puts its templates in
    # TEMPLATES DIRS instead, which would win over the three override apps above.
    "sites_conformes",
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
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
    "django_filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.humanize",  # loaded by the sites-conformes events templates
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.sitemaps",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
]

MIDDLEWARE = [
    # Outermost: times everything below it (cms/server_timing.py).
    "cms.server_timing.ServerTimingMiddleware",
    # Right after the timer: answers 304 to a revalidation before any other
    # work (cms/site_version.py).
    "cms.site_version.SiteVersionMiddleware",
    # Outside the session and CSRF middlewares, to see the cookies they set.
    "sites_conformes.core.middleware.PublicCacheMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # ?_profile=1 for a logged-in superuser: where the request spent its time (cms/profiling.py).
    "cms.profiling.ProfileMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]

ROOT_URLCONF = "cms.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            PROJECT_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "cms.wsgi.application"

DATABASES = {
    # conn_max_age: reuse connections across requests (gthread workers hold one
    # per thread). Without it every request paid a fresh connect + TLS handshake.
    "default": dj_database_url.config(default=os.environ.get("DATABASE_URL", ""), conn_max_age=600),
}
CONN_HEALTH_CHECKS = True

# Pages for anonymous visitors get `Cache-Control: public, max-age=…`
# (sites-conformes' PublicCacheMiddleware). Once that expires, the nginx proxy
# and browsers revalidate with the ETag of SiteVersionMiddleware: a 304 costs
# two small queries, so a short lifetime keeps pages fresh at almost no cost.
SF_PUBLIC_CACHE_MAX_AGE = int(os.environ.get("SF_PUBLIC_CACHE_MAX_AGE", 60))

# Wagtail looks image renditions up in the "renditions" cache alias when one
# exists; without it every {% image %} is a query (10 of the 61 on the home
# page). Per-process local memory is enough: renditions are immutable and
# keyed by image + filter, so the two gunicorn workers just warm up separately.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "renditions": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "renditions",
        "TIMEOUT": 86400,
    },
    # The alert snapshots, shared by every worker and instance so the RTE rate limit
    # (one call per 15 minutes) holds. `createcachetable` in manage_jobs.sh.
    "pfat_api": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "pfat_api_cache",
    },
    # Rendered catalogue pages for anonymous visitors, one per filter combination
    # and site version (cms/pages/catalog.py). Shared by every worker and instance:
    # a combination is rendered once, not once per process. Its own table, so that
    # culling it never drops an alert snapshot. `createcachetable` in manage_jobs.sh.
    "catalog": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "pfat_catalog_cache",
        "TIMEOUT": 86400,  # the site version changes every day anyway
        "OPTIONS": {"MAX_ENTRIES": 2000},
    },
}

# The alert and Climadiag API served under /api/ (packages/pfat-api).
PFAT_API = {
    "vigilance_app_id": os.environ.get("VIGILANCE_APP_ID"),
    "rte_client_id": os.environ.get("RTE_CLIENT_ID"),
    "rte_client_secret": os.environ.get("RTE_CLIENT_SECRET"),
    "rte_use_sandbox": os.environ.get("RTE_USE_SANDBOX", "false").lower() == "true",
    "climadiag_api_token": os.environ.get("CLIMADIAG_API_TOKEN"),
    "cache_alias": "pfat_api",
    **(
        {"climadiag_api_url": os.environ["CLIMADIAG_API_URL"]}
        if os.environ.get("CLIMADIAG_API_URL")
        else {}
    ),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

STATICFILES_DIRS = [
    PROJECT_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_URL = "/static/"

MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000

# Renditions come out as WebP: the editors upload PNG/JPEG screenshots that
# weigh up to 1.4 MB at width-1200. SVG and GIF are left alone. Existing
# renditions are regenerated with wagtail_update_image_renditions.
WAGTAILIMAGES_FORMAT_CONVERSIONS = {"png": "webp", "jpeg": "webp"}

# python:3.12-slim carries no system mime database, and 3.12's built-in table
# has no .webp entry (3.13 added one). django-storages falls back to
# mimetypes.guess_type, so every WebP rendition was uploaded as
# application/octet-stream. Register it explicitly - version- and
# image-independent.
mimetypes.add_type("image/webp", ".webp")

WAGTAIL_SITE_NAME = "Plus Frais Au Travail"
# Public origin of the site. Every absolute URL Django/Wagtail emits derives
# from it: media (AWS_S3_CUSTOM_DOMAIN), image.full_url, admin emails,
# canonical scheme. Override it while the site is reachable on a temporary
# host (e.g. the Scalingo proxy URL before the DNS cutover).
WAGTAILADMIN_BASE_URL = os.environ.get(
    "WAGTAILADMIN_BASE_URL", "https://plusfraisautravail.beta.gouv.fr"
)
# Documents are streamed by Django (/documents/<id>/<name>) rather than
# redirected to storage: the media bucket's public-read policy covers
# images only, so documents stay behind Wagtail's collection privacy and
# never get an anonymous /media/documents/ URL.
WAGTAILDOCS_SERVE_METHOD = "serve_view"
WAGTAILDOCS_EXTENSIONS = [
    "csv",
    "docx",
    "key",
    "odt",
    "pdf",
    "pptx",
    "rtf",
    "txt",
    "xlsx",
    "zip",
]

WAGTAILSEARCH_BACKENDS = {
    "default": {
        "BACKEND": "wagtail.search.backends.database",
    }
}

# Matches upstream sites-conformes' default admin path.
WAGTAILADMIN_PATH = "cms-admin/"
# The site has one language (the "fr" locale). Upstream enables Wagtail i18n for
# its fr/en demo; here it only cost a locale query per internal rich-text link
# (page.localized), 10 of the 62 queries on the home page.
WAGTAIL_I18N_ENABLED = False

# Upstream disables this by default too: "They can clash with Whitenoise and
# are normally not useful as we serve the statics from a trusted source."
# Confirmed independently here - django-dsfr 3.5.2's bundled
# dsfr.min.css/utility.min.css don't match the SHA-384 hashes hardcoded in
# its own checksums.py, so browsers silently blocked all DSFR styling on
# integrity mismatch with no server-side error.
DSFR_USE_INTEGRITY_CHECKSUMS = False

SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# wagtail.contrib.settings' context processor supplies the `settings`
# template variable that sites_conformes' header/footer overrides read
# CmsDsfrConfig from (site title, tagline, logo, etc.) - without it those
# all silently render empty instead of raising, which is why the header
# logo was missing and text fell back to whatever hardcoded English strings
# exist in the DSFR/sites_conformes templates rather than the DB-configured
# French content.
TEMPLATES[0]["OPTIONS"]["context_processors"].extend(
    [
        "wagtail.contrib.settings.context_processors.settings",
        "wagtailmenus.context_processors.wagtailmenus",
        "sites_conformes.core.context_processors.skiplinks",
    ]
)

INSTALLED_APPS.extend(
    [
        # Swapped-in ContentPage and BlogEntryPage (SF_*_MODEL): first, so its migrations
        # run before the sites_conformes.core ones that depend on it.
        "cms.pages",
        "dsfr",
        "sites_conformes.customimages",
        "sites_conformes.db_storage",  # media of a preview (cms/preview.py)
        "sites_conformes.blog",
        "sites_conformes.core",
        "sites_conformes.events",
        "sites_conformes.forms",
        "sites_conformes.menus",
        # No "sites_conformes.dashboard", unlike the package install doc: it needs wagtail_2fa,
        # django_otp and settings the package gives no default for (RELEASES_URL, ...), and
        # replaces the admin home and login pages.
        "treebeard",  # translations of the category tree form
        "wagtail_in_a_tree",  # category tree listing in the admin
        "wagtail.contrib.settings",
        "wagtail.contrib.typed_table_block",
        "wagtail.contrib.routable_page",
        "wagtail_honeypot",
        "wagtailmenus",
        "wagtailmarkdown",
        "sites_conformes.proconnect",
        "wagtail_notion_form",
        "sites_conformes_faq",
        "wagtail_block_clipboard",  # copy and paste of StreamField blocks in the admin
        "wagtail_block_dnd",  # drag StreamField blocks into other blocks in the admin
    ]
)

SF_CONTENTPAGE_MODEL = "cms_pages.ContentPage"
SF_BLOGENTRYPAGE_MODEL = "cms_pages.BlogEntryPage"

# Image model shipped by sites-conformes (alt text not prefilled with the title).
# Required: its migrations depend on it.
WAGTAILIMAGES_IMAGE_MODEL = "sites_conformes_customimages.CustomImage"

HOST_URL = "localhost"
# PostHog project key (public by nature - it ships in every page). Empty
# disables the loader; see packages/sites-conformes-posthog.
POSTHOG_KEY = os.environ.get("POSTHOG_KEY", "")

# Sentry: errors, performance traces and logs (std logging, INFO and up).
# The SDK reads SENTRY_DSN from the env; no DSN = disabled (dev, CI).
# send_default_pii stays off: no IPs, cookies or user emails leave the site.
# No middleware or signal spans: wrapping them cost a few ms on every catalogue render, traced or
# not. The view, templates and SQL queries are still traced.
sentry_sdk.init(
    traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
    enable_logs=True,
    integrations=[DjangoIntegration(middleware_spans=False, signals_spans=False)],
)

# sites_conformes reads this for {% canonical_url %}.
HOST_PROTO = urlsplit(WAGTAILADMIN_BASE_URL).scheme
PROCONNECT_ACTIVATED = False

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Matches upstream sites-conformes' pattern of deriving CSRF_TRUSTED_ORIGINS
# from ALLOWED_HOSTS. Skipped while ALLOWED_HOSTS is the "*" wildcard (see
# TODO in .github/workflows/infrastructure.yml) since "*" isn't a valid
# origin and Django requires a scheme+host per entry.
CSRF_TRUSTED_ORIGINS = [
    f"https://{host}" for host in ALLOWED_HOSTS if host not in ("*", "127.0.0.1", "localhost")
]
