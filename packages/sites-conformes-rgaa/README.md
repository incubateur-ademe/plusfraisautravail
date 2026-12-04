# sites-conformes-rgaa

Rend les emojis décoratifs accessibles dans les textes riches
[sites-conformes](https://github.com/betagouv/sites-conformes), en les
enveloppant dans le balisage recommandé par le DSFR :

```html
<span role="img" aria-hidden="true">🔥</span>
```

`aria-hidden="true"` masque l'emoji aux lecteurs d'écran - il reste
purement décoratif, le texte environnant porte déjà le sens.

## Ce que fait ce package

Les emojis sont enveloppés **au rendu** des textes riches, jamais dans le
contenu enregistré : le package surcharge le gabarit
`wagtailcore/shared/richtext.html` de Wagtail, par lequel passent les
`RichTextField`, les `RichTextBlock` et le filtre `richtext`. Rien à
lancer, rien à republier, et l'éditeur garde un contenu sans balisage
ajouté.

Les champs en texte brut (titres en `CharBlock`, noms de catégories) ne
sont pas concernés.

## Installation

```bash
uv add sites-conformes-rgaa
```

Ajouter à `INSTALLED_APPS`, **avant `"wagtail"`** pour que le gabarit du
package l'emporte sur celui de Wagtail :

```python
INSTALLED_APPS = ["sites_conformes_rgaa", ..., "wagtail", ...]
```

## Vérificateur de contenu de Wagtail

Le package remplace le vérificateur de la barre d'outils Wagtail (aperçu
dans l'éditeur et pages vues connecté) par `RgaaContentCheckerItem` :

- il lance toutes les règles axe rattachées à un test RGAA (étiquette
  `RGAAv4`, 66 règles dans axe 4.11), en plus des règles par défaut de
  Wagtail ;
- il signale les emojis lus par les lecteurs d'écran, c'est-à-dire ceux
  restés hors d'un élément `aria-hidden="true"` : titres et libellés en
  texte brut, pour lesquels la seule correction est de retirer l'emoji.
  La vérification est faite par `static/sites_conformes_rgaa/emoji_check.js`,
  enregistré avec `window.wagtail.userbar.registerCheck`.

Les messages des règles axe que Wagtail ne traduit pas restent en anglais.
Les règles automatiques ne couvrent qu'une partie du RGAA : elles ne
remplacent pas un audit.
