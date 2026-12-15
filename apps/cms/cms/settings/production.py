import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import MEDIA_CACHE_CONTROL, STORAGES, WAGTAILADMIN_BASE_URL

# base.py already reads DEBUG from env; removed the hardcoded
# False here so it can be flipped on prod (DEBUG=true) without a redeploy.

# WhiteNoise's manifest storage, but for the icon picker of django-dsfr (cms/storage.py).
STORAGES["staticfiles"]["BACKEND"] = "cms.storage.StaticFilesStorage"
STORAGES["default"]["BACKEND"] = "storages.backends.s3.S3Storage"

# TLS terminates at the Scalingo proxy / Scaleway ingress; both forward the
# scheme in X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Outgoing mail (contact form notifications), through Scaleway TEM in prod
# (infra/envs/prod). Without DEFAULT_FROM_EMAIL Django would try localhost:25 and the
# contact form would 500 on submit.
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
# No relay password = console backend: the mail is logged, not sent, and the
# contact form still completes (submission saved, Notion row pushed) instead
# of 500ing on an SMTP failure. Set EMAIL_HOST_PASSWORD to go live.
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if DEFAULT_FROM_EMAIL and EMAIL_HOST_PASSWORD
    else "django.core.mail.backends.console.EmailBackend"
)
if EMAIL_BACKEND.endswith("smtp.EmailBackend"):
    EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    # 465 and 2465 are implicit TLS, 587 is STARTTLS.
    EMAIL_USE_SSL = EMAIL_PORT in (465, 2465)
    EMAIL_USE_TLS = not EMAIL_USE_SSL
    EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "25"))
    SERVER_EMAIL = DEFAULT_FROM_EMAIL

AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
AWS_STORAGE_BUCKET_NAME = os.environ.get("AWS_STORAGE_BUCKET_NAME", "")
AWS_S3_ENDPOINT_URL = os.environ.get("AWS_S3_ENDPOINT_URL", "")
AWS_S3_REGION_NAME = os.environ.get("AWS_S3_REGION_NAME", "")
# django-storages defaults to True: an upload whose name is already taken then
# reuses that key and overwrites the object, so two images end up sharing one
# file, and deleting or replacing either one deletes the other's file too.
# Wagtail also truncates rendition names to 60 characters and relies on the
# storage to keep them unique. False adds a suffix instead, as sites-conformes
# does in its own settings.
AWS_S3_FILE_OVERWRITE = False
# Media URLs are plain https://<site>/media/<key>: the bucket is public-read
# (infra: object-bucket public_read) and the Scalingo nginx proxy serves and
# caches /media/ from it. No signature, so browsers and nginx can cache.
# Override AWS_S3_CUSTOM_DOMAIN with the bucket host
# (pfat-cms-media.s3.fr-par.scw.cloud) to bypass the proxy, e.g. before the
# DNS cutover.
AWS_QUERYSTRING_AUTH = False
_site_host = urlsplit(WAGTAILADMIN_BASE_URL).netloc
if not _site_host:
    raise ImproperlyConfigured(
        f"WAGTAILADMIN_BASE_URL must be an absolute URL, got {WAGTAILADMIN_BASE_URL!r}"
    )
AWS_S3_CUSTOM_DOMAIN = os.environ.get("AWS_S3_CUSTOM_DOMAIN", f"{_site_host}/media")
AWS_S3_OBJECT_PARAMETERS = {"CacheControl": os.environ.get("S3_CACHE_CONTROL", MEDIA_CACHE_CONTROL)}

try:
    from .local import *  # noqa: F403
except ImportError:
    pass
