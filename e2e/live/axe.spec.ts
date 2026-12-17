import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { appendFileSync } from 'node:fs'

// Weekly digest: the axe rules mapped to an RGAA test, the same ones as the
// Wagtail content checker (sites-conformes-rgaa), on every page of the
// sitemap. Reports, does not fail on violations: the digest goes to the job
// summary on GitHub, to the terminal otherwise.

type Finding = { help: string; impact: string; pages: Map<string, number> }

const IMPACT_ORDER = ['critical', 'serious', 'moderate', 'minor']

test('accessibilité RGAA des pages du plan du site', async ({ page, request }) => {
  test.setTimeout(20 * 60_000) // a few seconds per page
  const sitemap = await (await request.get('/sitemap.xml')).text()
  const paths = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => new URL(m[1]).pathname)
  expect(paths.length, 'pages in the sitemap').toBeGreaterThan(10)

  const findings = new Map<string, Finding>()
  const unreachable: string[] = []
  for (const path of paths) {
    const response = await page.goto(path)
    if (response?.status() !== 200) {
      unreachable.push(`${response?.status()} ${path}`)
      continue
    }
    const { violations } = await new AxeBuilder({ page }).withTags(['RGAAv4']).analyze()
    for (const v of violations) {
      const finding = findings.get(v.id) ?? { help: v.help, impact: v.impact ?? 'minor', pages: new Map() }
      findings.set(v.id, { ...finding, pages: new Map(finding.pages).set(path, v.nodes.length) })
    }
  }

  const digest = toMarkdown(paths.length, findings, unreachable)
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, digest)
  else console.log(digest)
  expect(unreachable, 'pages not answering 200').toEqual([])
})

function toMarkdown(total: number, findings: Map<string, Finding>, unreachable: string[]): string {
  const rules = [...findings].sort(
    ([, a], [, b]) => IMPACT_ORDER.indexOf(a.impact) - IMPACT_ORDER.indexOf(b.impact) || b.pages.size - a.pages.size,
  )
  const lines = [
    `## ♿ Accessibilité RGAA : ${total} pages, ${rules.length} règles non respectées\n`,
    ...unreachable.map((u) => `- ⚠️ page injoignable : ${u}`),
    '| Règle | Impact | Pages | Éléments |',
    '| --- | --- | ---: | ---: |',
    ...rules.map(
      ([id, f]) =>
        `| [${id}](https://dequeuniversity.com/rules/axe/4.14/${id}?lang=fr) ${f.help} | ${f.impact} | ${f.pages.size} | ${sum(f.pages)} |`,
    ),
    '',
    ...rules.map(
      ([id, f]) =>
        `<details><summary>${id} (${f.pages.size} pages)</summary>\n\n${[...f.pages]
          .map(([path, nodes]) => `- ${path} (${nodes})`)
          .join('\n')}\n</details>\n`,
    ),
  ]
  return lines.join('\n') + '\n'
}

const sum = (pages: Map<string, number>) => [...pages.values()].reduce((a, b) => a + b, 0)
