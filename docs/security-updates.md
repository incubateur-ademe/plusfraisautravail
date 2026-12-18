# Security updates of the CMS

Security fixes of **Django** and **Wagtail** ship to production without anyone, when the gate below finds them safe. Everything else opens a pull request, notifies on Discord and waits for a human. Scope: the CMS (`apps/cms`). The SPAs (`autodiag`, `alert-widget`, `climadiag`) and npm stay with human review.

Where things are:

| What | Where |
|---|---|
| Every value (lock, trusted packages, delays, smoke pages, window, labels) | `.github/security.json` |
| Every decision, with its tests | `.github/security/security.py`, `.github/security/tests/` |
| Smoke tests, Discord, the gate's comment | `.github/security/smoke.sh`, `notify.sh`, `pr-comment.sh` |
| The watch, the poll loop, the gate | `.github/workflows/_security-{watch,poll,gate}.yml`, called by `security-{watch,poll,gate}.yml` |
| Backup and smoke tests of every CMS deploy | `cms.yml`, `.github/scripts/scw-db-backup.sh` |
| Rolling back | [DEPLOY.md, Rolling back the CMS](../DEPLOY.md#7-rolling-back-the-cms) |

## The circuit

```
Wagtail notice (Discussions) ──► issue + Discord "be around at 14:00 UTC" ──► poll loop every 5 min
                                                                                     │
hourly watch, every 15 min Tue/Wed 11-17 UTC ◄───────────────────────────────────────┘
  │  advisories: the maintainers' own (Django release notes, Wagtail repository advisories) + OSV
  ├─► issue [ID] package — severity, per advisory affecting main; closed once main is fixed
  ├─► django/wagtail: fix pull request at once (uv lock --upgrade-package, commit via the API, signed)
  └─► any other package: Renovate's pull request, or ours after fallback_after_hours
                                   │
pull request by Renovate or the App ──► gate (pull_request_target, main's code, the PR read as data)
  ├─ not eligible ──► comment with the reasons, Discord if it is a security PR ──► human
  └─ eligible ──► Discord warning ──► ✅ CI green ──► production runs main ──► soak ──► re-check ──► the gate merges (App), Discord 🚀
                    (gate.preview true: preview of this commit and smoke tests every 2 min for 10 min,
                     Discord with the cancel link, before the merge; gate.auto_merge false: "ready", a human merges)
                                   │
push to main ──► cd.yml ──► backup ──► migrations ──► rollout ──► smoke tests of production ──► Discord on failure
```

### Phases

- **Phase 0** (done): backup before migrations, smoke tests of production, Discord, actions pinned by SHA, Renovate's `minimumReleaseAge`.
- **Phase 1** (done): watch, gate, preview and window. `gate.auto_merge` was `false`: the gate said "ready" and a human merged.
- **Phase 2** (now, since 2026-12-18): `gate.auto_merge` is `true`, the gate merges. `gate.preview` is `false`: a security fix of Django or Wagtail ships as soon as the CI passes and production runs main, without a preview nor a window; production is smoke-tested after the rollout. Speed wins for security fixes, and rule 8 keeps out any fix that brings a migration. Both settings are read from main, so a pull request cannot change them for itself.
- **Next**: Renovate's minor updates, not eligible, to be smoke-tested on a preview before a human merges them.

## Measurements

Measured in December 2026 on 11 Django and 7 Wagtail security releases (raw data with the study of this circuit).

**Where advisories appear first**, delay after the upload to PyPI:

| Source | Django | Wagtail |
|---|---|---|
| Maintainers: Django's release notes and security archive, Wagtail's repository advisories | −4 min to +1 h | 0 to +45 min |
| NVD, GitHub advisory not yet reviewed (no package, no version: unusable) | +1 h to +5 h | +2 h to never |
| **Reviewed GitHub advisory, OSV, PyPI `vulnerabilities`** (what Renovate, `pip-audit` and `uv audit` read) | **median 9.5 days, 5.6 h to 72 days**, some never | 2 h to 66 days, 2 batches out of 7 still missing |

Renovate's PR for Django 6.0.11 (#122) came 9 days 16 h after the release: 5 h after GitHub reviewed the advisory. Renovate is not slow, its source is. Hence the watch reads the maintainers' own sources, and keeps OSV for every other package.

**When releases come out:**

- **Django** pre-announces every security release a week before ("Notice of upcoming Django security releases", django-announce mailing list), with the hour. 23 of 25 releases in 2024-2026 came out on a Tuesday or Wednesday, between the 1st and 7th of the month; in 2026 always between 12:53 and 15:21 UTC.
- **Wagtail** pre-announces in the *Security Announcements* category of its GitHub Discussions, 6 to 12 days before, with an hour (`around 1400 UTC`). Releases came out up to 4 h 49 after the announced hour.

So the watch runs hourly, every 15 min on Tuesdays and Wednesdays 11:00-17:00 UTC, and every 5 min from 1 h before to 6 h after a Wagtail announced hour. Django's notice is a mailing list without a feed: **subscribe the team's address to [django-announce](https://groups.google.com/g/django-announce)**; the Tuesday-Wednesday window covers its releases.

## The watch

`security-watch.yml`, hourly and in the Django window; `just security-watch` runs it now. Each run reads the whole state and does what is missing, so a late or skipped run loses nothing:

- **An issue per advisory affecting `main`**, titled `[ID] package — severity`, label `sécurité`. An ID that ever had an issue, open or closed, gets no new one; an OSV record that aliases an advisory already known from the maintainers gets none either. The watch closes its own issues once `main` is no longer affected, never one written by a person.
- **An issue per pre-announced Wagtail release** `[WAGTAIL-NOTICE-n] …` (only discussions opened by Wagtail's owners, members or collaborators) and a Discord message: someone should be around. Nothing automatic follows from it, besides the poll loop.
- **The fix pull request** of a trusted package as soon as its fixed release is on PyPI: branch `security/<package>-<version>`, `uv lock --upgrade-package <package>==<version>` on a runner without secrets, then one commit through the GraphQL API (`createCommitOnBranch`) with the App's token. GitHub signs it, as main's ruleset requires; a `git push` would not be signed. Not opened again if that branch exists (a human closed it) or if a bot's pull request of this repository already updates the package (Renovate's); a fork's or a person's pull request naming the package does not count. `uv lock` runs in a job without any secret, as it may run a package's build code; only the lock goes, as an artifact, to the job holding the App's token.
- **Other packages**: Renovate opens their pull request (`vulnerabilityAlerts`). If it has not after `fallback_after_hours` (48 h), the watch opens one. The gate never lets those through: human review.
- If the fix cannot be prepared (the lock does not move to the fixed version), it says so once on the issue and on Discord, and tries again every hour.

## The gate

`security-gate.yml`, on `pull_request_target` of pull requests to `main`. It runs main's workflow and main's code, with write access and the secrets, on a **public** repository:

- it only looks at pull requests of `renovate[bot]` or of the App (`SECURITY_APP_BOT_LOGIN`), from this repository, not from a fork, and every commit of the pull request must be a verified one of either (anyone who can push to the branch could add one, and the squash merge would sign it as GitHub);
- it checks out the base commit, without credentials, and reads the pull request's files through the API **as data**: nothing of the pull request is installed, built or run;
- **labels never count**. `sécurité-auto` is only a display of its last decision.

A pull request is **eligible** only if all of these hold:

1. Only `apps/cms/uv.lock` changes, and in `apps/cms/pyproject.toml` at most the requirements on `django` and `wagtail`.
2. No package is added or removed, no source changes (registry, path, editable, git), the lock's options do not change, and the entry of every package whose version does not change is identical (no other file or hash behind the same version). Every changed package comes from `https://pypi.org/simple`, and every file the lock pins for it (URL and sha256) is one PyPI lists for that release.
3. `django` or `wagtail` changes, and was affected **at its old version** by an advisory of its **official source** (Django's release notes, Wagtail's repository advisories; an OSV record does not count).
4. Every change is a stable release of the same series (`8.1` → `8.1.1`, never `8.2`, never `rc`).
5. No changed package is still affected at its new version, and no advisory appears anywhere in the lock.
6. Every other package that changes is a dependency of the fixed package (a grouped update cannot ride along), and was published at least 24 h ago (`companions.min_age_hours`).
7. Every changed package has a wheel for the image (pure Python, or CPython Linux x86-64): nothing is built from sources.
8. No changed package adds a migration: the migration files of its old and new wheels, downloaded from PyPI and read as zips, are the same.
9. No changed release is yanked on PyPI.
10. **Django: its signed checksums.** Every file the lock pins for the new Django is listed, with the same sha256, in that release's checksum file on djangoproject.com, PGP-signed by one of the release managers' keys pinned in `trusted.django.signatures` (`.github/security/keys/django.asc`). A hijacked PyPI account is then not enough: the attacker would also need a release manager's private key. `gpgv` writes out only the text it verified, and only that text is read. Wagtail publishes no signature (nor do Django or Wagtail publish PEP 740 attestations on PyPI): its fixes wait instead (`gate.soak_minutes`).

Otherwise the gate comments with the reasons, and notifies Discord if it is a security pull request. It comments once and edits that comment at each run.

Then, for an eligible one, with the App's token:

0. **Warning** on Discord, with the run's link to cancel it, and when the merge may happen at the earliest. Best effort: a Discord outage does not hold the merge back.
1. **✅ CI** must pass on this commit.
2. **Production must run `main`**: the 🚀 Deploy job of the latest `cd.yml` run on `main` that reached it succeeded, and nothing of the CMS changed on `main` since. Otherwise merging would also ship what was not deployed. A deployment in progress is waited for. Not the deployments of the `cms` environment: the image build and the nightly e2e dump create some too.
3. **Preview** (skipped when `gate.preview` is `false`, the current setting: only Django and Wagtail fixes are ever eligible, so they merge once the CI passes and production runs main; production is smoke-tested after the rollout): the gate sets the `preview` label (with the App's token: a label set by `GITHUB_TOKEN` would not start `preview.yml`), and waits until the preview serves this commit. A preview is the CMS of the pull request on a copy of the anonymised production database, migrations included. The gate finds the preview's URL in `preview.yml`'s comment, and only tests a URL of a Scaleway container (`preview.url_pattern`): any workflow can comment as `github-actions[bot]`.

   This starts, without a person, a container running the new upstream release, with a database user on the production instance and the anonymised dump. Accepted: the pull request can only change the lock, to a security release of Django or Wagtail and the dependencies it needs, all from PyPI with the hashes PyPI lists; the same code reaches production minutes later anyway.
4. **Window** (skipped too when `gate.preview` is `false`): smoke tests of the preview every 2 min for 10 min (`window`), with a Discord message carrying the run's link. **To stop a fix, click "Cancel workflow" on that run.** Without a window, the only way to stop a fix is to cancel the gate's run, or close the pull request, while it waits for the CI.
5. **Soak**: no merge before the latest file upload of each trusted release plus `gate.soak_minutes` (Django 0, its checksums are signed; Wagtail 60 min). In the 2026 PyPI takeovers (LiteLLM, Telnyx), the malicious releases were quarantined within 2 h 30 to 3 h 45.
6. **Re-check**, just before the merge: the decision is computed again from the same files, with fresh advisories and PyPI facts (a yanked release, a new advisory), and main's lock and manifest must not have changed since the pull request's base (the merge would combine two locks the gate never judged).
7. **Pause**: an open issue labelled `sécurité-pause` (`gate.pause_label`; only people with triage rights can label) holds back every automatic merge: the gate says "ready" instead. Close the issue to resume. A label never lets anything through, it can only hold merges back.
8. **Merge**, `gate.auto_merge` `true`: `gh pr merge --squash --match-head-commit`, as the App, with a fresh token, then Discord 🚀. A direct merge and not auto-merge: auto-merge would stay on after a later push by Renovate and merge a commit the gate never saw. `--match-head-commit` refuses a commit pushed while the gate ran, and the ruleset still refuses a merge its checks do not allow. Every run of the gate also turns off any auto-merge left on the pull request. With `gate.auto_merge` `false`: comment and Discord "ready to merge", a human merges.

The preview is then destroyed by `preview.yml`'s nightly cleanup, a day after the pull request is closed.

### When Trivy blocks a fix

`✅ CI` includes Trivy on the lockfiles: any HIGH or CRITICAL vulnerability that has a fix fails it, including one in another package, published while the fix waits. The gate does not work around it: it says on the pull request and on Discord that Trivy blocks it. Then, in a separate pull request: fix that vulnerability, or, if it cannot be fixed at once, add its ID to a `.trivyignore` at the root with an expiry date (`CVE-2026-1234 exp:2027-01-15`). Then run the gate again: for the App's pull request, close it, delete its branch and run `just security-watch`, which opens it again; for Renovate's, tick its "rebase" checkbox. A push or a reopen by a person does not start the gate (Actions policy, below), and a person's commit makes the pull request not eligible anyway.

## Deployment

Every CMS deploy (`cms.yml`, see [DEPLOY.md](../DEPLOY.md#3-normal-deploy-flow)): manual backup of the database, migrations, rollout, smoke tests of production through the public hostname, Discord on failure. Deployments run one at a time (`concurrency` of `cd.yml`).

## Setup, once

### 1. The GitHub App (an admin of the incubateur-ademe organization)

Organization settings → Developer settings → GitHub Apps → New GitHub App:

- **Name**: `pfat-securite`. **Homepage URL**: this repository.
- **Webhook**: off. No callback URL, no OAuth on install, no device flow.
- **Repository permissions**: Contents read & write; Pull requests read & write; Issues read & write; Metadata read (mandatory). Nothing else, and in particular **not Workflows**: the App can never change `.github/workflows`.
- **Where can it be installed**: only on this account.
- Create it, then **Install** → *Only select repositories* → `plusfraisautravail`.
- Generate a private key.

Why an App: a merge, a commit or a label made with `GITHUB_TOKEN` starts no workflow, so the CI, the gate, the preview and the deploy would never run. The App's tokens last an hour and are scoped per step; a personal access token would be long-lived and tied to a person.

### 2. Variables and secrets of the repository

| Name | Kind | Value |
|---|---|---|
| `SECURITY_APP_CLIENT_ID` | variable | the App's Client ID |
| `SECURITY_APP_BOT_LOGIN` | variable | `pfat-securite[bot]` |
| `SECURITY_APP_PRIVATE_KEY` | secret | the private key (`.pem`), set by the admin: `gh secret set SECURITY_APP_PRIVATE_KEY < key.pem` |
| `SECURITY_WEBHOOK_URL` | secret | the Discord webhook (DEPLOY.md, 2.5) |

Without the App, the watch still opens issues and notifies, and the gate still comments; the fix pull requests, the preview and the window wait for it.

### 3. Repository and ruleset

- Main's ruleset `main`: pull request, `✅ CI`, signed commits, CodeQL, with `main` as its target. The App needs no bypass: it merges like a person would, once the checks pass, and the squash commit GitHub makes is signed.
- **Actions policy** (Settings → Actions → Policies): GitHub blocks `pull_request_target` on public repositories by default, and the gate then fails at startup ("workflow file issue"). The policy « Gate de sécurité : pull_request_target » allows that event for `.github/workflows/security-gate.yml` only, and only when `renovate[bot]` or `pfat-securite[bot]` triggers it.
- **Django's release managers**: when a release is signed by a key not in `trusted.django.signatures.fingerprints`, the fix goes to a human. Check the new key against the release manager's GitHub account and Django's announcement, then add its fingerprint and the key (`curl https://github.com/<login>.gpg`, `gpg --armor --export-options export-minimal --export <fingerprint>`) to `.github/security/keys/django.asc`, in a pull request.
- Renovate stays Mend's hosted App: `renovate.json` holds `minimumReleaseAge` (3 days, 7 for npm), which security pull requests skip.

## Rolling back

See [DEPLOY.md, Rolling back the CMS](../DEPLOY.md#7-rolling-back-the-cms). An automatic fix never brings a migration (rule 8), so reverting its commit with a pull request is enough.

## Testing without risk

- `just security-test`: the tests of every decision (also run by `✅ CI`).
- `just security-check <pr>`: what the gate would say of any pull request, computed locally from the API; changes nothing. On #122 (Django 6.0.11) it answers eligible, with its 7 CVEs; on #123 (grouped Renovate update) not eligible.
- `just smoke [url] [build]`: the smoke tests, of production by default or of a preview.
- **First real run** (2026-12-18): `main` was left on Wagtail 8.1, affected by the 7 advisories of 8.1.1 (2026-12-07), on purpose. The watch opened the 7 issues (#140 to #146) and the fix pull request `wagtail 8.1 → 8.1.1`; the gate found it eligible (#152). It also showed that `pull_request_target` needs the Actions policy below.

## Extraction to a shared repository

Written so the move is mechanical.

**Moves to the shared repository**: `security.py` and its tests, `smoke.sh`, `notify.sh`, `pr-comment.sh`, and the reusable workflows `_security-watch.yml`, `_security-poll.yml`, `_security-gate.yml`, called as `org/repo/.github/workflows/_security-gate.yml@<sha>`. Another ecosystem (Composer for Drupal) is another adapter class next to `UvPyPI`, and other advisory sources next to the two here.

**Stays here**: `.github/security.json`; the thin callers `security-watch.yml`, `security-poll.yml`, `security-gate.yml` (triggers, crons, `secrets: inherit`); what is specific to this deployment (`cms.yml` and its backup, `preview.yml`); the App, variables and secrets.

Before the move, the reusable workflows would take the path of `security.json` as an input, and check out the shared repository's scripts next to this one's configuration.
