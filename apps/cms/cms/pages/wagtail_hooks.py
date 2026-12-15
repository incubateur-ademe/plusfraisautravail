"""Wagtail escapes validation error messages (``messages.validation_error``
joins them as plain strings), so ContentPage.clean() can't emit a link.
Turn admin page URLs inside error lists into links client-side instead."""

from django.http import HttpResponseRedirect
from django.urls import path, reverse
from django.utils.safestring import mark_safe
from sites_conformes.core.models import CatalogIndexPage
from wagtail import hooks
from wagtail.admin.widgets import Button

from cms.pages.change_type import change_type_view, target_models

LINKIFY_ERRORLIST_URLS = mark_safe(r"""<script>
document.addEventListener("DOMContentLoaded", () => {
  for (const li of document.querySelectorAll(".messages .errorlist li")) {
    li.innerHTML = li.innerHTML.replace(/(\/[\w-]+\/pages\/\d+\/edit\/)/g, '<a href="$1">$1</a>');
  }
});
</script>""")


@hooks.register("insert_global_admin_js")
def linkify_errorlist_urls():
    return LINKIFY_ERRORLIST_URLS


@hooks.register("register_admin_urls")
def change_page_type_urls():
    return [
        path("pages/<int:page_id>/changer-type/", change_type_view, name="cms_change_page_type")
    ]


@hooks.register("register_page_header_buttons")
def change_page_type_button(page, user, view_name, next_url=None):
    if page.permissions_for_user(user).can_publish() and target_models(page):
        yield Button(
            "Changer le type",
            reverse("cms_change_page_type", args=[page.pk]),
            icon_name="doc-empty-inverse",
            priority=25,
        )


@hooks.register("before_serve_page")
def drop_empty_catalog_filters(page, request, serve_args, serve_kwargs):
    """« Tous », dans les filtres à choix unique d'un catalogue (cms/catalog_filters.html), envoie
    ?category= ou ?tag= vide sans JS ; sites-conformes renverrait une 404 pour tag=. On redirige
    vers l'URL sans ces paramètres vides."""
    if not isinstance(page, CatalogIndexPage):
        return None
    params = request.GET.copy()
    empty = [key for key in ("category", "tag") if "" in params.getlist(key)]
    if not empty:
        return None
    for key in empty:
        params.setlist(key, [value for value in params.getlist(key) if value])
    query = params.urlencode()
    return HttpResponseRedirect(request.path + (f"?{query}" if query else ""))
