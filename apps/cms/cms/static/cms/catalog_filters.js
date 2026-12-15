// Filtres des pages catalogue (cms/catalog_filters.html). Le DSFR ouvre et ferme chaque liste
// (.fr-collapse) ; ce script ajoute ce qu'on attend d'une liste déroulante : une seule ouverte
// à la fois, fermée par Échap (le focus revient au bouton) ou par un clic ailleurs.
(function () {
  "use strict";

  function conceal(panel) {
    if (!panel.classList.contains("fr-collapse--expanded")) return;
    var api = window.dsfr && window.dsfr(panel);
    if (api && api.collapse) api.collapse.conceal();
    // Repli : le bouton du DSFR bascule l'état de la liste.
    else document.querySelector('[aria-controls="' + panel.id + '"]').click();
  }

  document.querySelectorAll(".pfat-catalog-filters").forEach(function (form) {
    var panels = Array.prototype.slice.call(form.querySelectorAll(".pfat-filter__panel"));

    panels.forEach(function (panel) {
      var toggle = form.querySelector('[aria-controls="' + panel.id + '"]');

      toggle.addEventListener("click", function () {
        panels.forEach(function (other) {
          if (other !== panel) conceal(other);
        });
      });

      panel.closest(".pfat-filter").addEventListener("keydown", function (event) {
        if (event.key === "Escape" && panel.classList.contains("fr-collapse--expanded")) {
          conceal(panel);
          toggle.focus();
        }
      });
    });

    document.addEventListener("click", function (event) {
      panels.forEach(function (panel) {
        if (!panel.closest(".pfat-filter").contains(event.target)) conceal(panel);
      });
    });

    // Décocher une catégorie décoche aussi ses sous-catégories (comme le filtre de sites-conformes).
    form.addEventListener("change", function (event) {
      var input = event.target;
      if (input.type !== "checkbox" || input.checked || !input.dataset.path) return;
      form.querySelectorAll('[data-path^="' + input.dataset.path + '"]').forEach(function (child) {
        child.checked = false;
      });
    });
  });
})();
