import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Page } from '@playwright/test'
import { expect, test } from '../fixtures'

// Filtres des catalogues (apps/cms/cms/static/cms/catalog_filters.js) sur deux catalogues
// synthétiques, créés par e2e/catalog-filters.seed.py : pas besoin du contenu du dump.
const MULTIPLE = '/e2e-catalogue-multiple/'
const UNIQUE = '/e2e-catalogue-unique/'
const status = (page: Page) => page.locator('#catalog-results-status')
const count = (page: Page) => page.locator('#catalog-results-count')
const focusedId = (page: Page) => page.evaluate(() => document.activeElement?.id ?? '')
const expanded = (page: Page, id: string) =>
  page.locator(`#${id}`).evaluate((panel) => panel.classList.contains('fr-collapse--expanded'))

test.beforeAll(() => {
  execFileSync('uv', ['run', 'python', 'manage.py', 'shell'], {
    cwd: fileURLToPath(new URL('../../apps/cms', import.meta.url)),
    input: readFileSync(new URL('../catalog-filters.seed.py', import.meta.url)),
    env: { ...process.env, DJANGO_SETTINGS_MODULE: 'cms.settings.e2e' },
    stdio: ['pipe', 'ignore', 'inherit'],
  })
})

// La page ne se recharge pas : la marque posée sur window survit aux mises à jour.
async function open(page: Page, path: string) {
  await page.goto(path)
  await page.waitForFunction(() => document.documentElement.hasAttribute('data-fr-js'))
  await page.evaluate(() => ((window as unknown as { marker: boolean }).marker = true))
}
// Ouvre une liste et attend la fin de son dépliement.
async function openList(page: Page, id: string) {
  await page.click(`#${id}-toggle`)
  await expect.poll(() => expanded(page, id)).toBe(true)
  await page.waitForTimeout(350)
}
// Les noms du jeu de données (préfixés : ils sont uniques dans toute la base, dump compris).
const n = (name: string) => `E2E ${name}`
// Id d'une liste d'après son libellé, et id d'une case ou d'un bouton radio d'après le sien :
// les id sont faits de clés primaires.
async function listId(page: Page, label: string) {
  const id = await page.locator('.pfat-filter > p.fr-label').getByText(label, { exact: true }).getAttribute('id')
  return id!.replace(/-label$/, '')
}
const inputId = async (page: Page, label: string) =>
  (await page.getByLabel(label, { exact: true }).getAttribute('id'))!
const notReloaded = (page: Page) =>
  page.evaluate(() => (window as unknown as { marker?: boolean }).marker === true)

// Retarde les réponses du catalogue chargées par le script (fetch), pas les navigations.
function delayFetches(page: Page, delays: number[]) {
  let n = 0
  return page.route(
    (url) => url.pathname.startsWith('/e2e-catalogue-'),
    async (route) => {
      if (route.request().resourceType() === 'fetch') {
        await new Promise((resolve) => setTimeout(resolve, delays[Math.min(n++, delays.length - 1)]))
      }
      await route.fallback()
    },
  )
}

test.describe('catalogue à sélection multiple', () => {
  test('chaque case met les résultats à jour sur place', async ({ page }) => {
    await open(page, MULTIPLE)
    await expect(page.getByRole('button', { name: 'Appliquer les filtres' })).toBeHidden()

    const sectors = await listId(page, n('Secteurs'))
    const size = await listId(page, n('Taille'))
    await openList(page, sectors)
    const btp = await inputId(page, n('BTP'))
    await page.getByLabel(n('BTP'), { exact: true }).check({ force: true })
    await expect(page).toHaveURL(/\?category=e2e-btp$/)
    await expect(count(page)).toHaveText('8 résultats')
    await expect(status(page)).toHaveText('8 résultats')
    expect(await notReloaded(page)).toBe(true)
    expect(await expanded(page, sectors)).toBe(true)
    expect(await focusedId(page)).toBe(btp)
    // Les sous-catégories en fin de ligne, les autres listes à leur place.
    const toggles = await page.locator('.pfat-filter__toggle').evaluateAll((all) => all.map((b) => b.id))
    const sub = await listId(page, `Sous-catégories de ${n('BTP')}`)
    expect(toggles).toEqual([`${sectors}-toggle`, `${size}-toggle`, 'catalog-filter-tag-0-toggle', `${sub}-toggle`])
    // La liste remplacée est toujours une liste du DSFR : elle se ferme et se rouvre.
    await page.click(`#${sectors}-toggle`)
    await expect.poll(() => expanded(page, sectors)).toBe(false)
    await openList(page, sectors)
  })

  test('le contenu du catalogue reste affiché, sauf la description propre à une catégorie', async ({ page }) => {
    const body = page.getByText('Contenu du catalogue e2e.')
    const industry = page.getByText('Description de l’industrie e2e.')
    await open(page, MULTIPLE)
    await expect(body).toBeVisible()

    // La réponse partielle omet le contenu : celui affiché reste en place.
    await openList(page, await listId(page, n('Secteurs')))
    await page.getByLabel(n('BTP'), { exact: true }).check({ force: true })
    await expect(count(page)).toHaveText('8 résultats')
    await expect(body).toBeVisible()
    expect(await notReloaded(page)).toBe(true)

    // Une catégorie seule avec sa description la montre à la place du contenu.
    await page.getByLabel(n('BTP'), { exact: true }).uncheck({ force: true })
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}$`))
    await page.getByLabel(n('Industrie'), { exact: true }).check({ force: true })
    await expect(industry).toBeVisible()
    await expect(body).toBeHidden()

    // Le contenu à remettre n'est plus dans la page : elle s'ouvre en entier.
    await page.getByLabel(n('Industrie'), { exact: true }).uncheck({ force: true })
    await expect(body).toBeVisible()
    await expect(industry).toBeHidden()
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}$`))
  })

  test('ouvrir une liste prépare ses choix : le clic suivant ne charge plus rien', async ({ page }) => {
    await open(page, MULTIPLE)
    const prefetched: string[] = []
    let asked = 0
    page.on('request', (request) => {
      if (request.resourceType() !== 'fetch') return
      if (request.headers()['x-catalog-prefetch']) prefetched.push(new URL(request.url()).search)
      else asked++
    })
    const sectors = await listId(page, n('Secteurs'))
    await openList(page, sectors)
    // Une réponse partielle par choix de la liste, demandées une à une.
    await expect.poll(() => prefetched.some((search) => /category=e2e-btp/.test(search))).toBe(true)
    expect(prefetched.every((search) => search.includes('fragment=1'))).toBe(true)
    await page.waitForLoadState('networkidle')

    await page.getByLabel(n('BTP'), { exact: true }).check({ force: true })
    await expect(count(page)).toHaveText('8 résultats')
    await expect(page).toHaveURL(/\?category=e2e-btp$/)
    expect(asked).toBe(0)
    expect(await notReloaded(page)).toBe(true)
  })

  test('seule la dernière réponse compte, et Précédent / Suivant rejouent les filtres', async ({ page }) => {
    await open(page, MULTIPLE)
    // La première réponse arrive après les suivantes.
    await delayFetches(page, [1500, 1500, 0])
    await openList(page, await listId(page, n('Secteurs')))
    const industry = await inputId(page, n('Industrie'))
    for (const name of ['Agriculture', 'Logistique', 'Industrie']) {
      await page.getByLabel(n(name), { exact: true }).click({ force: true })
    }
    await expect(page).toHaveURL(/category=e2e-agriculture&category=e2e-logistique&category=e2e-industrie$/)
    await page.waitForTimeout(1800) // la réponse périmée est arrivée, et ignorée
    await expect(page.locator('[data-catalog-region="active"] .fr-tag')).toHaveText(
      ['Agriculture', 'Logistique', 'Industrie'].map(n),
    )
    await expect(page.getByLabel(n('Industrie'), { exact: true })).toBeChecked()
    expect(await focusedId(page)).toBe(industry)
    const final = await count(page).textContent()

    await page.goBack()
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}$`))
    await expect(page.getByLabel(n('Industrie'), { exact: true })).not.toBeChecked()
    await page.goForward()
    await expect(page.getByLabel(n('Industrie'), { exact: true })).toBeChecked()
    await expect(count(page)).toHaveText(final!)
    expect(await notReloaded(page)).toBe(true)
  })

  test('Échap ferme la liste, qui sort aussitôt de l’ordre de tabulation', async ({ page }) => {
    for (const delay of [50, 150]) {
      await open(page, MULTIPLE)
      const sectors = await listId(page, n('Secteurs'))
      const size = await listId(page, n('Taille'))
      const btp = await inputId(page, n('BTP'))
      await page.focus(`#${sectors}-toggle`)
      await page.keyboard.press('Enter')
      await expect.poll(() => expanded(page, sectors)).toBe(true)
      await page.keyboard.press('Tab')
      expect(await focusedId(page)).toBe(btp)
      await page.keyboard.press('Escape')
      expect(await focusedId(page)).toBe(`${sectors}-toggle`)
      await page.waitForTimeout(delay)
      await page.keyboard.press('Tab')
      expect(await focusedId(page), `Tab ${delay} ms après Échap`).toBe(`${size}-toggle`)
    }
  })

  test('une réponse lente ne rouvre pas la liste et ne reprend pas le focus', async ({ page }) => {
    await open(page, MULTIPLE)
    await delayFetches(page, [1000])
    const sectors = await listId(page, n('Secteurs'))
    const size = await listId(page, n('Taille'))
    await openList(page, sectors)
    await page.getByLabel(n('Agriculture'), { exact: true }).check({ force: true })
    await page.keyboard.press('Escape')
    await page.keyboard.press('Tab') // vers la liste suivante
    await expect(page).toHaveURL(/category=e2e-agriculture$/)
    await page.waitForTimeout(300)
    expect(await expanded(page, sectors)).toBe(false)
    expect(await focusedId(page)).toBe(`${size}-toggle`)

    // Focus hors des blocs remplacés : il y reste.
    await openList(page, sectors)
    await page.getByLabel(n('Logistique'), { exact: true }).check({ force: true })
    await page.keyboard.press('Escape')
    await page.locator('header a').first().focus()
    const outside = await page.evaluate(() => document.activeElement?.outerHTML)
    await expect(page).toHaveURL(/category=e2e-logistique$/)
    await page.waitForTimeout(300)
    expect(await expanded(page, sectors)).toBe(false)
    expect(await page.evaluate(() => document.activeElement?.outerHTML)).toBe(outside)
  })

  test('retirer les étiquettes déplace le focus sans double annonce', async ({ page }) => {
    await open(page, `${MULTIPLE}?category=e2e-agriculture&tag=e2e-balise`)
    // Le nom de l'étiquette reste du texte.
    const balise = page.getByRole('button', { name: `Retirer ${n('<b>x</b> "q"')}` })
    await expect(balise).toHaveText(n('<b>x</b> "q"'))
    expect(await page.locator('[data-catalog-region] b').count()).toBe(0)

    await page.getByRole('button', { name: `Retirer ${n('Agriculture')}` }).click()
    await expect(page).toHaveURL(/\?tag=e2e-balise$/)
    await expect(balise).toBeFocused()
    await expect(status(page)).toHaveText(/^\d+ résultats?$/)
    expect(await notReloaded(page)).toBe(true)

    await status(page).evaluate((s) => (s.textContent = 'avant'))
    await balise.press('Enter')
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}$`))
    await expect(count(page)).toBeFocused()
    await page.waitForTimeout(300)
    await expect(status(page)).toHaveText('avant') // le titre focalisé est lu, pas annoncé deux fois
  })

  test('« Réinitialiser les filtres », au bout des listes, retire tout sur place', async ({ page }) => {
    await open(page, `${MULTIPLE}?category=e2e-agriculture&tag=e2e-chaleur`)
    const reset = page.getByRole('link', { name: 'Réinitialiser les filtres' })
    await reset.click()
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}$`))
    await expect(page.locator('[data-catalog-region="active"] .fr-tag')).toHaveCount(0)
    await expect(count(page)).toBeFocused()
    expect(await notReloaded(page)).toBe(true)

    // Toujours affiché ; sans filtre actif, pas d'entrée d'historique en plus.
    const entries = await page.evaluate(() => history.length)
    await reset.click()
    await expect(count(page)).toBeFocused()
    expect(await page.evaluate(() => history.length)).toBe(entries)
  })

  test('un échec de chargement ouvre la page filtrée normalement', async ({ page }) => {
    await open(page, MULTIPLE)
    const failing = (url: URL) => url.pathname === MULTIPLE
    await page.route(failing, (route) =>
      route.request().resourceType() === 'fetch' ? route.fulfill({ status: 500 }) : route.fallback(),
    )
    const length = await page.evaluate(() => history.length)
    await openList(page, 'catalog-filter-tag-0')
    await page.getByLabel(n('Chaleur'), { exact: true }).check({ force: true })
    await expect(page).toHaveURL(/\?tag=e2e-chaleur$/)
    await page.waitForLoadState()
    expect(await notReloaded(page)).toBe(false)
    expect(await page.evaluate(() => history.length)).toBe(length + 1)
    // Précédent dont le chargement échoue : la page se recharge, sans entrée en double.
    await page.evaluate(() => ((window as unknown as { marker: boolean }).marker = true))
    await openList(page, 'catalog-filter-tag-0')
    await page.unroute(failing)
    await page.getByLabel(n('Organisation'), { exact: true }).check({ force: true })
    await expect(page).toHaveURL(/tag=e2e-organisation$/)
    const before = await page.evaluate(() => history.length)
    await page.route(failing, (route) =>
      route.request().resourceType() === 'fetch' ? route.fulfill({ status: 500 }) : route.fallback(),
    )
    const reloaded = page.waitForEvent('load')
    await page.goBack()
    await reloaded
    expect(await notReloaded(page)).toBe(false)
    await expect(page).toHaveURL(/\?tag=e2e-chaleur$/)
    await expect(page.getByLabel(n('Chaleur'), { exact: true })).toBeChecked()
    expect(await page.evaluate(() => history.length)).toBe(before)
  })

  test('les étiquettes marchent sans notre script, et sans JS', async ({ browser, page, baseURL }) => {
    // Le DSFR seul retire l'étiquette au clic : le formulaire doit partir quand même.
    await page.route('**/cms/catalog_filters*.js', (route) => route.abort())
    await page.goto(`${MULTIPLE}?category=e2e-agriculture&tag=e2e-chaleur`)
    await page.waitForFunction(() => document.documentElement.hasAttribute('data-fr-js'))
    await page.getByRole('button', { name: `Retirer ${n('Agriculture')}` }).click()
    await expect(page).toHaveURL(new RegExp(`${MULTIPLE}\\?tag=e2e-chaleur#posts-list$`))

    const context = await browser.newContext({ javaScriptEnabled: false, baseURL })
    await context.route('**/*', (route) =>
      new URL(route.request().url()).origin === new URL(baseURL!).origin ? route.fallback() : route.abort(),
    )
    const noJs = await context.newPage()
    await noJs.goto(`${MULTIPLE}?category=e2e-agriculture&tag=e2e-chaleur`)
    await noJs.getByRole('button', { name: `Retirer ${n('Chaleur')}` }).click()
    await expect(noJs).toHaveURL(new RegExp(`${MULTIPLE}\\?category=e2e-agriculture#posts-list$`))
    await noJs.locator(`label[for="${await inputId(noJs, n('Organisation'))}"]`).click()
    await noJs.getByRole('button', { name: 'Appliquer les filtres' }).click()
    await expect(noJs).toHaveURL(/category=e2e-agriculture&tag=e2e-organisation#posts-list$/)
    await context.close()
  })
})

test.describe('catalogue à sélection unique', () => {
  test('une seule liste de catégories, un seul « Tous », les flèches regroupées', async ({ page }) => {
    await open(page, UNIQUE)
    await expect(page.locator('[id^="catalog-filter-category-"][id$="-toggle"]')).toHaveCount(1)
    await expect(page.locator('#catalog-filter-category-all-label')).toHaveText('Catégorie')
    await openList(page, 'catalog-filter-category-all')
    const panel = page.locator('#catalog-filter-category-all')
    await expect(panel.locator('.pfat-filter__group')).toHaveText([n('Secteurs'), n('Taille')])
    await expect(panel.getByRole('radio', { name: 'Tous' })).toBeChecked()
    const tpe = panel.getByRole('radio', { name: n('TPE'), exact: true })
    await expect(tpe).toHaveAccessibleDescription(n('Taille'))

    await tpe.check({ force: true })
    await expect(page).toHaveURL(/\?category=e2e-tpe$/)
    expect(await focusedId(page)).toBe(await tpe.getAttribute('id'))
    // En sélection unique, l'étiquette du choix seul.
    await expect(page.locator('[data-catalog-region="active"] .fr-tag')).toHaveText([n('TPE')])

    // Au plus un chargement pour les quatre flèches : aucun si l'ouverture de la liste a déjà
    // préparé ce choix (les requêtes préparées ne comptent pas).
    let fetches = 0
    page.on('request', (request) => {
      if (request.resourceType() === 'fetch' && !request.headers()['x-catalog-prefetch']) fetches++
    })
    for (let i = 0; i < 4; i++) await page.keyboard.press('ArrowUp')
    await page.waitForTimeout(800)
    expect(fetches).toBeLessThanOrEqual(1)
    const focused = await focusedId(page)
    const value = await page.locator(`#${focused}`).getAttribute('value')
    await expect(page).toHaveURL(new RegExp(`category=${value}$`))
    expect(await expanded(page, 'catalog-filter-category-all')).toBe(true)

    await panel.getByRole('radio', { name: 'Tous' }).check({ force: true })
    await expect(page).toHaveURL(new RegExp(`${UNIQUE}$`))
    await expect(count(page)).toHaveText('20 résultats')
    await page.goBack()
    await expect(page).toHaveURL(/category=/)
    expect(await notReloaded(page)).toBe(true)
  })
})
