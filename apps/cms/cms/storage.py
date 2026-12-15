"""Static files of production (cms.settings.production): WhiteNoise's manifest
storage, which serves each file under a name carrying its hash.

Except django-dsfr's icon picker, the « Sélectionner une icône » button of the
icon fields (sites-conformes' DsfrIconPickerWidget). Its script finds its
stylesheet, images and icon lists next to itself: it cuts its own URL at
/js/ with js\\/([a-z\\.-]+)$, which misses a hashed name like
universal-icon-picker.min.3cf187759361.js (digits). The picker then fetched
.../universal-icon-picker.min.3cf187759361.jsstylesheets/... (404) and opened
unstyled at the bottom of the page, without icons. Its unhashed name, which
collectstatic keeps beside the hashed one, matches.
"""

from django.core.files.storage import FileSystemStorage
from whitenoise.storage import CompressedManifestStaticFilesStorage

UNHASHED = ("django-dsfr/icon-picker/",)


class StaticFilesStorage(CompressedManifestStaticFilesStorage):
    def url(self, name, force=False):
        if name and name.startswith(UNHASHED):
            return FileSystemStorage.url(self, name)
        return super().url(name, force)
