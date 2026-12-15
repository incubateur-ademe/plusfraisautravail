// Filtres des pages catalogue (cms/catalog_filters.html).
// Le DSFR ouvre et ferme chaque liste (.fr-collapse) ; ce script ajoute ce qu'on attend d'une liste
// déroulante (une seule ouverte à la fois, fermée par Échap, le focus revenant au bouton, ou par un
// clic ailleurs) et applique chaque choix sur place : il charge la page filtrée en arrière-plan et
// remplace les blocs [data-catalog-region] (résultats, filtres actifs, formulaire, titre…), sans
// recharger la page ni déplacer le focus (RGAA 7.4), puis annonce le nombre de résultats (RGAA 7.5).
// Sans JS, le bouton « Appliquer les filtres » envoie le formulaire.
(function () {
  "use strict";

  var FORM = ".pfat-catalog-filters";
  var DEBOUNCE_MS = 300; // flèches dans des boutons radio : un seul chargement à la fin
  var ARROWS = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];

  if (!document.querySelector(FORM) || !window.fetch || !window.DOMParser || !window.history.pushState) return;

  var status = document.getElementById("catalog-results-status");
  var hint = document.querySelector(".pfat-catalog-filters__hint");
  var controller = null;
  var sequence = 0;
  var timer = null;
  var arrowAt = 0;

  function form() {
    return document.querySelector(FORM);
  }

  function enhance() {
    form().classList.add("pfat-catalog-filters--auto");
  }

  function conceal(panel) {
    if (!panel.classList.contains("fr-collapse--expanded")) return;
    var api = window.dsfr && window.dsfr(panel);
    if (api && api.collapse) api.collapse.conceal();
    // Repli : le bouton du DSFR bascule l'état de la liste.
    else document.querySelector('[aria-controls="' + panel.id + '"]').click();
  }

  function expandedPanels() {
    return Array.prototype.slice.call(document.querySelectorAll(FORM + " .pfat-filter__panel.fr-collapse--expanded"));
  }

  // L'URL de la page filtrée : les champs du formulaire, sans les valeurs vides (« Tous »), et sans
  // ?page= : changer un filtre ramène à la première page.
  function filteredUrl() {
    var params = new URLSearchParams();
    new FormData(form()).forEach(function (value, key) {
      if (value !== "" && key !== "page") params.append(key, value);
    });
    var url = new URL(form().action, window.location.href);
    url.hash = "";
    url.search = params.toString();
    return url.href;
  }

  function announce(text) {
    if (!status) return;
    // Vider d'abord : un même texte (« 3 résultats » deux fois de suite) est annoncé à nouveau.
    status.textContent = "";
    window.setTimeout(function () {
      status.textContent = text;
    }, 100);
  }

  // Remplace les blocs de la page par ceux de la page chargée. focusId : le champ (ou le lien) à qui
  // redonner le focus ; openId : la liste à laisser ouverte.
  function swap(doc, focusId, openId) {
    var scrollTop = openId && document.getElementById(openId) ? document.getElementById(openId).scrollTop : 0;

    document.querySelectorAll("[data-catalog-region]").forEach(function (region) {
      var name = region.getAttribute("data-catalog-region");
      var next = doc.querySelector('[data-catalog-region="' + name + '"]');
      if (!next) return;
      next = document.importNode(next, true);
      if (name === "filters") {
        next.classList.add("pfat-catalog-filters--auto");
        var panel = openId && next.querySelector("#" + CSS.escape(openId));
        if (panel) {
          // Ouverte d'emblée : le DSFR l'instancie dans cet état (MutationObserver).
          panel.classList.add("fr-collapse--expanded");
          next.querySelector('[aria-controls="' + openId + '"]').setAttribute("aria-expanded", "true");
        }
      }
      region.replaceWith(next);
    });
    if (doc.title) document.title = doc.title;

    var open = openId && document.getElementById(openId);
    if (open) open.scrollTop = scrollTop;

    var target = focusId && document.getElementById(focusId);
    if (!target && open) target = document.querySelector('[aria-controls="' + openId + '"]');
    if (target) target.focus({ preventScroll: true });

    var count = document.getElementById("catalog-results-count");
    if (count) announce(count.textContent.replace(/\s+/g, " ").trim());
  }

  // focus : function (doc) -> id à focaliser, appelée une fois la page reçue.
  function update(url, options) {
    options = options || {};
    window.clearTimeout(timer);
    if (controller) controller.abort();
    controller = window.AbortController ? new AbortController() : null;
    var current = ++sequence;

    fetch(url, { headers: { Accept: "text/html" }, signal: controller && controller.signal, credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error(response.status);
        return response.text();
      })
      .then(function (html) {
        if (current !== sequence) return; // une réponse plus récente est attendue
        var doc = new DOMParser().parseFromString(html, "text/html");
        if (options.push) window.history.pushState({ catalogFilters: true }, "", url);
        swap(doc, options.focus ? options.focus(doc) : null, options.open || null);
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") return;
        if (current !== sequence) return;
        // En cas d'échec, la page filtrée s'ouvre normalement.
        window.location.assign(url);
      });
  }

  // Un choix dans une liste.
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.closest || !input.closest(FORM) || !input.name) return;

    // Décocher une catégorie décoche aussi ses sous-catégories (comme le filtre de sites-conformes).
    if (input.type === "checkbox" && !input.checked && input.dataset.path) {
      form()
        .querySelectorAll('[data-path^="' + input.dataset.path + '"]')
        .forEach(function (child) {
          child.checked = false;
        });
    }

    var panel = input.closest(".pfat-filter__panel");
    var options = {
      push: true,
      open: panel && panel.id,
      focus: function () {
        return input.id;
      },
    };
    var url = filteredUrl();
    window.clearTimeout(timer);
    if (Date.now() - arrowAt < 100) {
      timer = window.setTimeout(function () {
        update(url, options);
      }, DEBOUNCE_MS);
    } else {
      update(url, options);
    }
  });

  // Retirer un filtre actif, ou tous : même mise à jour sur place que le lien sans JS.
  document.addEventListener(
    "click",
    function (event) {
      var link = event.target.closest && event.target.closest('[data-catalog-region="active"] a[href]');
      if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      // Le DSFR retirerait l'étiquette lui-même : la page chargée la remplace.
      event.stopPropagation();

      var tags = Array.prototype.slice.call(document.querySelectorAll('[data-catalog-region="active"] .fr-tag--dismiss'));
      var index = tags.indexOf(link);
      var url = new URL(link.href, window.location.href);
      url.hash = "";
      update(url.href, {
        push: true,
        focus: function (doc) {
          // L'étiquette suivante (elle prend la place de celle retirée), sinon la précédente,
          // sinon le nombre de résultats.
          var left = doc.querySelectorAll('[data-catalog-region="active"] .fr-tag--dismiss');
          var next = index >= 0 && (left[index] || left[left.length - 1]);
          if (next) {
            next.id = next.id || "catalog-active-filter-focus";
            return next.id;
          }
          return "catalog-results-count";
        },
      });
    },
    true,
  );

  // Liste déroulante : une seule ouverte, fermée par un clic ailleurs.
  document.addEventListener("click", function (event) {
    expandedPanels().forEach(function (panel) {
      var filter = panel.closest(".pfat-filter");
      if (!filter.contains(event.target)) conceal(panel);
    });
  });

  document.addEventListener("keydown", function (event) {
    if (ARROWS.indexOf(event.key) !== -1 && event.target.type === "radio") arrowAt = Date.now();
    if (event.key !== "Escape") return;
    var filter = event.target.closest && event.target.closest(FORM + " .pfat-filter");
    var panel = filter && filter.querySelector(".pfat-filter__panel.fr-collapse--expanded");
    if (!panel) return;
    conceal(panel);
    filter.querySelector(".pfat-filter__toggle").focus();
  });

  // Précédent / Suivant : les filtres de l'entrée d'historique.
  window.history.replaceState({ catalogFilters: true }, "", window.location.href);
  window.addEventListener("popstate", function (event) {
    if (!event.state || !event.state.catalogFilters) return;
    update(window.location.href, {});
  });

  enhance();
  if (hint) hint.hidden = false;
})();
