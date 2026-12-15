import datetime

from django import forms
from django.db import models
from django.template.loader import render_to_string
from django.urls import reverse
from modelcluster.fields import ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.models import PreviewableMixin
from wagtail.search import index


class Theme(models.Model):
    name = models.CharField("Nom", max_length=100, unique=True)

    panels = [FieldPanel("name")]

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Thème"
        ordering = ["name"]


class Question(PreviewableMixin, index.Indexed, ClusterableModel):
    # no drafts/revisions (DraftStateMixin), add when editors ask for them
    question = models.CharField("Question", max_length=255)
    answer = RichTextField("Réponse")
    authors = ParentalManyToManyField(
        "sites_conformes_blog.Person",
        verbose_name="Auteurs",
        blank=True,
        help_text="Les auteurs se créent dans Fragments > Personnes.",
    )
    show_authors = models.BooleanField(
        "Afficher les auteurs",
        default=False,
        help_text="En italique au-dessus de la réponse (rôle - nom - organisation). "
        "Sinon les auteurs restent une information interne.",
    )
    date = models.DateField(
        "Date",
        null=True,
        blank=True,
        default=datetime.date.today,
        help_text="Date de la réponse ou de sa dernière mise à jour (non affichée).",
    )
    theme = models.ForeignKey(
        Theme,
        verbose_name="Thème",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="questions",
    )
    link_page = models.ForeignKey(
        "wagtailcore.Page",
        verbose_name="Lien interne",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Affiché en bouton « En savoir plus » sous la réponse.",
    )
    link_url = models.URLField(
        "Lien externe",
        max_length=2000,
        blank=True,
        default="",
        help_text="Ignoré si un lien interne est renseigné.",
    )
    link_text = models.CharField(
        "Texte du lien",
        max_length=255,
        blank=True,
        default="",
        help_text="« En savoir plus » si vide.",
    )

    panels = [
        FieldPanel("question"),
        FieldPanel("answer"),
        MultiFieldPanel(
            [FieldPanel("link_page"), FieldPanel("link_url"), FieldPanel("link_text")],
            heading="En savoir plus",
        ),
        # Theme above the authors: at the bottom of the form, editors forgot it.
        MultiFieldPanel([FieldPanel("theme"), FieldPanel("date")], heading="Organisation"),
        FieldPanel("authors", widget=forms.CheckboxSelectMultiple),
        FieldPanel("show_authors"),
    ]

    search_fields = [
        index.SearchField("question"),
        index.SearchField("answer"),
        index.AutocompleteField("question"),
    ]

    @property
    def link(self):
        return self.link_page.url if self.link_page else self.link_url

    @property
    def usage_url(self):
        """Admin « Utilisation » view, linked from the listing's usage count column."""
        return reverse("wagtailsnippets_sites_conformes_faq_question:usage", args=[self.pk])

    @property
    def link_is_external(self):
        return bool(self.link_url) and not self.link_page

    @property
    def authors_line(self):
        return ", ".join(
            " - ".join(filter(None, [p.role, p.name, str(p.organization or "")]))
            for p in self.authors.all()
        )

    def links_to(self, page):
        """Whether « En savoir plus » points at ``page`` (the internal link, or an
        external link set to the page's own URL)."""
        if page is None or not self.link:
            return False
        return self.link_page_id == page.pk or self.link in (page.url, page.full_url)

    @property
    def accordion(self):
        return self.accordion_for()

    def accordion_for(self, page=None):
        """Dict for django-dsfr's {% dsfr_accordion %} tag. On ``page``, a link
        back to that same page is left out: the reader is already there."""
        # id is per question, so the same question listed twice on
        # one page would share an id - pass a prefix if that ever happens.
        context = {"question": self, "show_link": bool(self.link) and not self.links_to(page)}
        return {
            "id": f"faq-{self.pk or 'preview'}",
            "title": self.question,
            "content": render_to_string("sites_conformes_faq/question.html", context),
        }

    def get_preview_template(self, request, mode_name):
        return "sites_conformes_faq/preview.html"

    def __str__(self):
        return self.question

    class Meta:
        verbose_name = "Question"
        verbose_name_plural = "Questions"
        ordering = ["question"]
