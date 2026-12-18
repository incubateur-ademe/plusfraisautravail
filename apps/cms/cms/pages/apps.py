from django.apps import AppConfig


class PagesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cms.pages"
    label = "cms_pages"
    verbose_name = "Pages"

    def ready(self):
        from cms.image_filters import patch_image_filters
        from cms.query_dedup import patch_repeated_queries

        from .catalog import patch_catalog_index_page

        patch_catalog_index_page()
        patch_repeated_queries()
        patch_image_filters()
