// Filtres des pages catalogue (cms/catalog_filters.html).
// Le DSFR ouvre et ferme chaque liste (.fr-collapse) ; ce script ajoute ce qu'on attend d'une liste
// déroulante (une seule ouverte à la fois, fermée par Échap, le focus revenant au bouton, ou par un
// clic ailleurs ; une liste fermée sort de l'ordre de tabulation dès sa fermeture) et applique
// chaque choix sur place : il charge la page filtrée en arrière-plan et remplace les blocs
// [data-catalog-region] (résultats, filtres actifs, formulaire, titre…), sans recharger la page ni
// déplacer le focus (RGAA 7.4), puis annonce le nombre de résultats (RGAA 7.5).
// Sans JS, le bouton « Appliquer les filtres » et le formulaire de chaque étiquette suffisent.
(function () {
  "use strict";

  var FORM = ".pfat-catalog-filters";
  var PANEL = ".pfat-filter__panel";
  var EXPANDED = "fr-collapse--expanded";
  var REGION = "[data-catalog-region]";
  var COUNT_ID = "catalog-results-count";
  var DEBOUNCE_MS = 300; // flèches dans des boutons radio : un seul chargement à la fin
  var PREFETCH_DELAY_MS = 150; // une liste ouverte puis aussitôt refermée ne charge rien
  var PREFETCH_MAX = 20; // choix d'une liste préparés à son ouverture
  var ARROWS = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];

  if (!document.querySelector(FORM)) return;
  var enhanced = !!(
    window.fetch &&
    window.DOMParser &&
    window.history.pushState &&
    window.URLSearchParams &&
    window.Map &&
    window.URL
  );

  var status = document.getElementById("catalog-results-status");
  var sequence = 0;
  // Réponses reçues ou attendues, par URL de la réponse partielle : revenir à une combinaison
  // déjà vue (Précédent, cocher puis décocher), ou choisir ce que l'ouverture d'une liste a déjà
  // préparé, ne refait pas de requête. Le temps de la page seulement.
  var responses = new Map();
  var RESPONSES_MAX = 60;
  var prefetching = null; // la liste dont les choix se préparent
  var timer = null;
  var arrowAt = 0;

  function form() {
    return document.querySelector(FORM);
  }

  function toggleOf(panel) {
    return document.querySelector('[aria-controls="' + panel.id + '"]');
  }

  // Une liste fermée (ou en train de se fermer) n'est pas atteignable au clavier.
  function setOpen(panel, open) {
    panel.inert = !open;
  }

  function isOpen(panel) {
    return !!panel && panel.classList.contains(EXPANDED) && !panel.inert;
  }

  function conceal(panel) {
    if (!panel.classList.contains(EXPANDED)) return;
    setOpen(panel, false);
    var api = window.dsfr && window.dsfr(panel);
    if (api && api.collapse) api.collapse.conceal();
    // Repli : le bouton du DSFR bascule l'état de la liste.
    else toggleOf(panel).click();
  }

  // Sans le JS du DSFR, les listes restent dépliées dans le flux : rien à rendre inerte.
  function closeAllInert(root) {
    if (!document.documentElement.hasAttribute("data-fr-js")) return;
    root.querySelectorAll(PANEL).forEach(function (panel) {
      setOpen(panel, panel.classList.contains(EXPANDED));
    });
  }

  // L'URL de la page filtrée : les champs du formulaire, sans les valeurs vides (« Tous »), et sans
  // ?page= : changer un filtre ramène à la première page.
  function urlOf(formElement) {
    var params = new URLSearchParams();
    new FormData(formElement).forEach(function (value, key) {
      if (value !== "" && key !== "page") params.append(key, value);
    });
    var url = new URL(formElement.action, window.location.href);
    url.hash = "";
    url.search = params.toString();
    return url.href;
  }

  // La réponse partielle de la même page : seulement les blocs remplacés (cms/catalog_fragment.html).
  function fragmentOf(url) {
    var fragment = new URL(url);
    fragment.hash = "";
    fragment.searchParams.set("fragment", "1");
    return fragment.href;
  }

  // La réponse partielle, demandée une seule fois même si un clic arrive pendant sa préparation.
  function load(fragment, low) {
    var known = responses.get(fragment);
    if (known) {
      responses.delete(fragment); // la plus récemment servie, gardée le plus longtemps
      responses.set(fragment, known);
      return known;
    }
    var options = { headers: { Accept: "text/html" }, credentials: "same-origin" };
    if (low) {
      options.priority = "low";
      options.headers["X-Catalog-Prefetch"] = "1"; // pour les tests e2e : préparée, pas demandée
    }
    var html = fetch(fragment, options).then(function (response) {
      if (!response.ok) throw new Error(response.status);
      return response.text();
    });
    responses.set(fragment, html);
    html.catch(function () {
      if (responses.get(fragment) === html) responses.delete(fragment);
    });
    if (responses.size > RESPONSES_MAX) responses.delete(responses.keys().next().value);
    return html;
  }

  // L'URL qu'aurait la page si l'on choisissait cette case ou ce bouton radio (comme onChange).
  function urlWith(input) {
    var formElement = form();
    var saved = Array.prototype.map.call(formElement.elements, function (element) {
      return [element, element.checked];
    });
    if (input.type === "radio") {
      input.checked = true;
    } else {
      input.checked = !input.checked;
      if (!input.checked && input.dataset.path) {
        formElement.querySelectorAll('[data-path^="' + input.dataset.path + '"]').forEach(function (child) {
          child.checked = false;
        });
      }
    }
    var url = urlOf(formElement);
    saved.forEach(function (pair) {
      pair[0].checked = pair[1];
    });
    return url;
  }

  // Prépare, une à la fois et en priorité basse, la réponse de chaque choix de la liste ouverte :
  // le clic qui suit l'affiche sans attendre. S'arrête quand la liste se ferme.
  function prefetch(panel) {
    var token = {};
    prefetching = token;
    window.setTimeout(function () {
      if (prefetching !== token || !isOpen(panel)) return;
      var queue = [];
      panel.querySelectorAll("input[name]").forEach(function (input) {
        if (input.disabled || queue.length >= PREFETCH_MAX) return;
        var fragment = fragmentOf(urlWith(input));
        if (!responses.has(fragment) && queue.indexOf(fragment) === -1) queue.push(fragment);
      });
      (function next() {
        if (prefetching !== token || !queue.length || !isOpen(panel) || !panel.isConnected) return;
        load(queue.shift(), true).then(next, next);
      })();
    }, PREFETCH_DELAY_MS);
  }

  function announce(text) {
    if (!status) return;
    // Vider d'abord : un même texte (« 3 résultats » deux fois de suite) est annoncé à nouveau.
    status.textContent = "";
    window.setTimeout(function () {
      status.textContent = text;
    }, 100);
  }

  // Remplace les blocs de la page par ceux de la page chargée.
  // options.origin : l'élément qui a déclenché la mise à jour ; options.focus(doc) : l'id à qui
  // donner le focus s'il est encore sur l'origine (ou perdu) ; options.open : la liste ouverte au
  // départ, rouverte seulement si elle l'est encore.
  function swap(doc, options) {
    var regions = Array.prototype.slice.call(document.querySelectorAll(REGION));
    var active = document.activeElement;
    var inRegions =
      active &&
      regions.some(function (region) {
        return region.contains(active);
      });
    var lost = !active || active === document.body;

    // Où remettre le focus : rien à faire s'il est hors des blocs remplacés (l'utilisateur est passé
    // ailleurs) ; sur la cible demandée s'il est resté sur l'origine ; sinon sur le même élément.
    var focusId = null;
    if (lost || (inRegions && active === options.origin)) {
      focusId = options.focus ? options.focus(doc) : active && active.id;
    } else if (inRegions) {
      focusId = active.id || null;
    }

    var openPanel = options.open && document.getElementById(options.open);
    var openId = isOpen(openPanel) ? options.open : null;
    var scrollTop = openId ? openPanel.scrollTop : 0;

    regions.forEach(function (region) {
      var name = region.getAttribute("data-catalog-region");
      var next = doc.querySelector('[data-catalog-region="' + name + '"]');
      if (!next || next.hasAttribute("data-catalog-keep")) return;
      next = document.importNode(next, true);
      if (name === "filters") {
        next.classList.add("pfat-catalog-filters--auto");
        var panel = openId && next.querySelector("#" + CSS.escape(openId));
        if (panel) {
          // Ouverte d'emblée : le DSFR l'instancie dans cet état (MutationObserver).
          panel.classList.add(EXPANDED);
          next.querySelector('[aria-controls="' + openId + '"]').setAttribute("aria-expanded", "true");
        }
        closeAllInert(next);
      }
      region.replaceWith(next);
    });
    if (doc.title) document.title = doc.title;

    var open = openId && document.getElementById(openId);
    if (open) {
      open.scrollTop = scrollTop;
      // Les choix de la liste restée ouverte mènent maintenant à d'autres combinaisons.
      if (enhanced) prefetch(open);
    }

    var target = focusId && document.getElementById(focusId);
    if (!target && focusId && open) target = toggleOf(open);
    if (!target && (lost || inRegions)) target = document.getElementById(COUNT_ID);
    if (target) target.focus({ preventScroll: true });

    // Le focus sur « N résultats » le fait déjà lire : pas de seconde annonce.
    var count = document.getElementById(COUNT_ID);
    if (count && document.activeElement !== count) announce(count.textContent.replace(/\s+/g, " ").trim());
  }

  // options.push : nouvelle entrée d'historique ; options.popstate : l'URL est déjà la bonne.
  function update(url, options) {
    window.clearTimeout(timer);
    var current = ++sequence;

    load(fragmentOf(url), false)
      .then(function (html) {
        if (current !== sequence) return; // une réponse plus récente est attendue
        var doc = new DOMParser().parseFromString(html, "text/html");
        // La réponse partielle omet le contenu de la page, gardé tel qu'affiché. S'il ne l'est pas
        // (une catégorie avec sa propre description était choisie), la page complète s'ouvre.
        var kept = doc.querySelector('[data-catalog-region="description"][data-catalog-keep="body"]');
        if (kept && !document.querySelector('[data-catalog-region="description"][data-catalog-body]')) {
          if (options.popstate) window.location.reload();
          else window.location.assign(url);
          return;
        }
        if (options.push) window.history.pushState({ catalogFilters: true }, "", url);
        swap(doc, options);
      })
      .catch(function () {
        if (current !== sequence) return;
        // En cas d'échec, la page filtrée s'ouvre normalement, sans entrée d'historique en double.
        if (options.popstate) window.location.reload();
        else window.location.assign(url);
      });
  }

  // Un choix dans une liste.
  function onChange(event) {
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

    var panel = input.closest(PANEL);
    var options = {
      push: true,
      origin: input,
      open: panel && panel.id,
      focus: function () {
        return input.id;
      },
    };
    var url = urlOf(form());
    window.clearTimeout(timer);
    if (Date.now() - arrowAt < 100) {
      timer = window.setTimeout(function () {
        update(url, options);
      }, DEBOUNCE_MS);
    } else {
      update(url, options);
    }
  }

  // Retirer un filtre actif : le formulaire de l'étiquette, ou le lien « Réinitialiser » au bout des
  // listes.
  function onDismiss(event) {
    var tag = event.target.closest && event.target.closest('[data-catalog-region="active"] .fr-tag--dismiss');
    var reset = event.target.closest && event.target.closest(".pfat-catalog-filters__reset a[href]");
    if (!tag && !reset) return;
    if (reset && (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) return;
    event.preventDefault();
    // Le DSFR retirerait l'étiquette lui-même : la page chargée la remplace.
    event.stopPropagation();

    var url;
    if (tag) {
      url = urlOf(tag.form);
    } else {
      url = new URL(reset.href, window.location.href);
      url.hash = "";
      url = url.href;
    }
    var tags = Array.prototype.slice.call(document.querySelectorAll('[data-catalog-region="active"] .fr-tag--dismiss'));
    var index = tags.indexOf(tag);
    var here = new URL(window.location.href);
    here.hash = "";
    update(url, {
      // « Réinitialiser » sans filtre actif : pas d'entrée d'historique en double.
      push: url !== here.href,
      origin: tag || reset,
      focus: function (doc) {
        // L'étiquette suivante (elle prend la place de celle retirée), sinon la précédente,
        // sinon le nombre de résultats.
        var left = doc.querySelectorAll('[data-catalog-region="active"] .fr-tag--dismiss');
        var next = index >= 0 && (left[index] || left[left.length - 1]);
        if (next) {
          next.id = next.id || "catalog-active-filter-focus";
          return next.id;
        }
        return COUNT_ID;
      },
    });
  }

  if (enhanced) {
    document.addEventListener("change", onChange);
    document.addEventListener("click", onDismiss, true);
  }
  // Sans mise à jour sur place, le formulaire de l'étiquette s'envoie : le garde-fou de
  // cms/catalog_filters.html empêche le DSFR de retirer le bouton avant.

  // Liste déroulante : une seule ouverte, fermée par un clic ailleurs.
  document.addEventListener(
    "click",
    function (event) {
      var toggle = event.target.closest && event.target.closest(FORM + " .pfat-filter__toggle");
      if (!toggle) return;
      var panel = document.getElementById(toggle.getAttribute("aria-controls"));
      // Avant le DSFR : la liste sort de l'ordre de tabulation dès qu'elle commence à se fermer.
      if (panel) setOpen(panel, toggle.getAttribute("aria-expanded") !== "true");
    },
    true,
  );
  document.addEventListener("click", function (event) {
    document.querySelectorAll(FORM + " " + PANEL + "." + EXPANDED).forEach(function (panel) {
      if (!panel.closest(".pfat-filter").contains(event.target)) conceal(panel);
    });
  });
  // Toute ouverture ou fermeture par le DSFR (bouton, Échap du DSFR…).
  document.addEventListener(
    "dsfr.disclose",
    function (event) {
      if (!event.target.matches || !event.target.matches(PANEL)) return;
      setOpen(event.target, true);
      if (enhanced) prefetch(event.target);
    },
    true,
  );
  document.addEventListener(
    "dsfr.conceal",
    function (event) {
      if (!event.target.matches || !event.target.matches(PANEL)) return;
      setOpen(event.target, false);
      if (prefetching) prefetching = null;
    },
    true,
  );

  document.addEventListener("keydown", function (event) {
    if (ARROWS.indexOf(event.key) !== -1 && event.target.type === "radio") arrowAt = Date.now();
    if (event.key !== "Escape") return;
    var filter = event.target.closest && event.target.closest(FORM + " .pfat-filter");
    var panel = filter && filter.querySelector(PANEL + "." + EXPANDED);
    if (!panel) return;
    conceal(panel);
    filter.querySelector(".pfat-filter__toggle").focus();
  });

  if (document.documentElement.hasAttribute("data-fr-js")) {
    closeAllInert(document);
  } else {
    new MutationObserver(function (records, observer) {
      if (!document.documentElement.hasAttribute("data-fr-js")) return;
      observer.disconnect();
      closeAllInert(document);
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-fr-js"] });
  }

  if (!enhanced) return;

  // Précédent / Suivant : les filtres de l'entrée d'historique.
  window.history.replaceState({ catalogFilters: true }, "", window.location.href);
  window.addEventListener("popstate", function (event) {
    if (!event.state || !event.state.catalogFilters) return;
    update(window.location.href, { popstate: true });
  });

  form().classList.add("pfat-catalog-filters--auto");
})();
