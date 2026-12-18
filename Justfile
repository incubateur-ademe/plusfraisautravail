# plusfraisautravail - local dev commands
#
# Run `just` to list available recipes, or `just <recipe>` to run one.
# Requires: node 22+, uv, opentofu (`tofu`), awscli (for bucket sync).

set shell := ["bash", "-cu"]
set dotenv-load := true

# ── default ──────────────────────────────────────────────────────────────

default:
    @just --list

# ── install / bootstrap ──────────────────────────────────────────────────

# Install all JS workspace dependencies + sync the CMS venv.
install:
    npm install
    cd apps/cms && uv sync --extra dev

# Just the JS side.
install-js:
    npm install

# Just the CMS's Python side.
install-cms:
    cd apps/cms && uv sync --extra dev

# ── dev servers ──────────────────────────────────────────────────────────

# Run the autodiag SPA on :5173 (http://localhost:5173/autodiag/).
autodiag:
    npm run dev --workspace @pfat/autodiag

# Run the alert-widget SPA on :5173 (http://localhost:5173/alert-widget/).
# Vite proxies /api/* -> http://localhost:8080 - start `just cms` in another terminal.
alert-widget:
    npm run dev --workspace @pfat/alert-widget

# Run the climadiag SPA on :5173 (http://localhost:5173/climadiag/).
# Vite proxies /api/* -> http://localhost:8080 - start `just cms` in another terminal.
climadiag:
    npm run dev --workspace @pfat/climadiag

# Run the CMS locally on :8080 (auto-reload), with the alert API under /api/.
# Requires apps/cms/.env - copy from .env.example.
cms:
    cd apps/cms && DJANGO_SETTINGS_MODULE=cms.settings.dev uv run python manage.py runserver 8080

# Django shell against the PROD database, read-write - every ORM write hits
# production. Pass a command to run it non-interactively:
#   just cms-shell-prod -c "from wagtail.images import get_image_model; print(get_image_model().objects.count())"
[positional-arguments]
cms-shell-prod *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    # tofu's S3 backend needs the SCW keys from .env, same as the other
    # prod recipes - without it `tofu output` 403s on state load.
    cd "{{justfile_directory()}}/infra/envs/prod"
    set -a && source ../../../.env && set +a
    # The database has no public endpoint: tunnel through the SSH bastion.
    bastion="$(../../tofu.sh output -raw bastion_ip 2>/dev/null || true)"
    if [ -z "$bastion" ] || [ "$bastion" = null ]; then
      echo "No SSH bastion: run 'just bastion-up' first (and 'just bastion-down' after)." >&2
      exit 1
    fi
    host="$(../../tofu.sh output -raw cms_db_host)"
    port="$(../../tofu.sh output -raw cms_db_port)"
    name="$(../../tofu.sh output -raw cms_db_name)"
    pw="$(../../tofu.sh output -raw cms_db_password)"
    # The RDB password contains % ) + < = - dj_database_url parses
    # DATABASE_URL as a URI, so the raw password can't be interpolated
    # (% starts an escape, + decodes to a space). Percent-encode it.
    pw_enc="$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$pw")"
    # Local end of the tunnel to the database's private address, closed on exit.
    socket="$(mktemp -u)"
    ssh -f -N -M -S "$socket" -o ExitOnForwardFailure=yes -p 61000 \
      -L 15432:"$host":"$port" bastion@"$bastion"
    trap 'ssh -S "$socket" -O exit bastion@"$bastion" 2>/dev/null' EXIT
    url="postgresql://cms:${pw_enc}@127.0.0.1:15432/${name}?sslmode=require"
    cd "{{justfile_directory()}}/apps/cms"
    # "$@" via just's positional args, so a multi-line -c "..." script stays
    # one argument instead of being word-split.
    DATABASE_URL="$url" DJANGO_SETTINGS_MODULE=cms.settings.dev \
      uv run python manage.py shell "$@"

# Extract translatable strings from the wagtail-notion-form package into its French .po file.
makemessages-notion-form:
    cd packages/wagtail-notion-form/wagtail_notion_form && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py makemessages -l fr

# Extract translatable strings from the sites-conformes-footer-partners package into its French .po file.
makemessages-footer-partners:
    cd packages/sites-conformes-footer-partners/sites_conformes_footer_partners && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py makemessages -l fr

# Extract translatable strings from the sites-conformes-header-logo package into its French .po file.
makemessages-header-logo:
    cd packages/sites-conformes-header-logo/sites_conformes_header_logo && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py makemessages -l fr

# Compile all .po files (including the local packages) into .mo, so translations take effect.
# wagtail-notion-form, sites-conformes-footer-partners, and sites-conformes-header-logo live
# outside apps/cms's tree, so compilemessages doesn't reach them - compiled separately below.
compilemessages-cms:
    cd apps/cms && DJANGO_SETTINGS_MODULE=cms.settings.dev uv run python manage.py compilemessages -l fr
    cd packages/wagtail-notion-form/wagtail_notion_form && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py compilemessages -l fr
    cd packages/sites-conformes-footer-partners/sites_conformes_footer_partners && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py compilemessages -l fr
    cd packages/sites-conformes-header-logo/sites_conformes_header_logo && ../../../apps/cms/.venv/bin/python ../../../apps/cms/manage.py compilemessages -l fr

# Run the CMS (with the API) + alert-widget together.
dev:
    @echo "Run in two terminals:"
    @echo "  just cms"
    @echo "  just alert-widget"

# ── build ────────────────────────────────────────────────────────────────

# Build everything (all JS workspaces).
build:
    npm run build

build-autodiag:
    npm run build --workspace @pfat/autodiag

build-alert-widget:
    npm run build --workspace @pfat/alert-widget

build-climadiag:
    npm run build --workspace @pfat/climadiag

# Build the CMS container image locally.
# Context is the repo root, not apps/cms: the Dockerfile COPYs packages/*,
# which apps/cms depends on via editable path sources outside its own tree.
build-cms:
    docker build -f apps/cms/Dockerfile -t pfat-cms:local .

# ── e2e ──────────────────────────────────────────────────────────────────
# Database: E2E_DATABASE_URL (default postgresql:///pfat_e2e), created beforehand.

# Restore the nightly anonymised prod dump into the e2e database, then migrate.
# E2E_DUMP_FILE=path restores a local dump instead of downloading the latest.
e2e-restore:
    ./e2e/restore.sh

# Serve the CMS on the e2e database like in production, on E2E_PORT (8765).
e2e-serve:
    #!/usr/bin/env bash
    set -euo pipefail
    cd apps/cms
    export DJANGO_SETTINGS_MODULE=cms.settings.e2e
    uv run python manage.py compilemessages -l fr >/dev/null
    exec uv run python manage.py runserver "${E2E_PORT:-8765}"

# Check every Storybook story of the SPAs (render, accessibility with axe)
# and the autodiag journeys on its build.
e2e-spa:
    npm run test:spa

# Accessibility digest (axe, RGAA rules) of every page of the sitemap, on
# production or on LIVE_URL. Runs every Monday in CI (axe-weekly.yml).
e2e-axe-live:
    cd e2e && npx playwright test --config live.config.ts

# Regenerate the reference screenshots of the stories, in the same Linux
# image as CI (fonts render differently on macOS). Review the PNG diff before committing.
e2e-spa-update-snapshots:
    #!/usr/bin/env bash
    set -euo pipefail
    npm run build-storybook
    version=$(node -p "require('@playwright/test/package.json').version")
    docker run --rm --platform linux/amd64 -v "$PWD":/work -w /work/e2e \
      -e E2E_SNAPSHOTS=1 -e E2E_STORIES_ONLY=1 \
      "mcr.microsoft.com/playwright:v$version-noble" \
      npx playwright test --config spa.config.ts spa/stories.spec.ts --update-snapshots=changed

# ── test / lint ──────────────────────────────────────────────────────────

# Run all checks: JS build + CMS tests (the API's included) + ruff + ESLint.
check: build test-cms lint-cms lint-js

# CMS and local packages tests, with coverage (threshold in apps/cms/pyproject.toml).
test-cms:
    cd apps/cms && uv run python manage.py compilemessages -l fr
    cd apps/cms && uv run pytest

# Python lint (ruff, config in ruff.toml): CMS and every package.
lint-cms:
    cd apps/cms && uv run ruff check ../../apps ../../packages
    cd apps/cms && uv run ruff format --check ../../apps ../../packages

# Auto-fix ruff issues where possible.
fmt-cms:
    cd apps/cms && uv run ruff check --fix ../../apps ../../packages
    cd apps/cms && uv run ruff format ../../apps ../../packages

# JS lint (ESLint, config in eslint.config.js) + api-client type check.
lint-js:
    npm run lint

# ── pre-commit hooks ─────────────────────────────────────────────────────

# Install the git pre-commit hook (one-time, run after cloning).
install-hooks:
    cd apps/cms && uv run pre-commit install

# Run all hooks on every tracked file (handy after editing the config).
hooks:
    cd apps/cms && uv run pre-commit run --all-files

# OpenTofu fmt + validate (prod env).
tf-fmt:
    cd infra && tofu fmt -recursive

tf-validate:
    cd infra/envs/prod && tofu init -backend=false && tofu validate

# ── containers ───────────────────────────────────────────────────────────

# Run the locally built CMS image (requires .env in apps/cms/).
run-cms-container: build-cms
    docker run --rm -p 8081:8080 --env-file apps/cms/.env pfat-cms:local

# ── infra (opentofu) ─────────────────────────────────────────────────────

# Init the prod stack. Run once; needs SCW_* env vars set.
tf-init:
    infra/tofu.sh init

# Plan the prod stack.
tf-plan:
    infra/tofu.sh plan

# Apply the prod stack (interactive confirm).
tf-apply:
    infra/tofu.sh apply

# About EUR 0.03/hour, SSH keys of the Scaleway project. Only `ip` (or the
# bastion_allowed_ip_ranges of terraform.tfvars) can reach it: `just bastion-up 203.0.113.7`.
# Remove it after the session: `just bastion-down`.
# Create the SSH bastion to the database's Private Network (occasional admin session).
bastion-up ip="":
    infra/tofu.sh apply -var bastion_enabled=true {{ if ip != "" { "-var 'bastion_allowed_ip_ranges=[\"" + ip + "/32\"]'" } else { "" } }} -target=scaleway_vpc_gateway_network.bastion
    @echo "Bastion: ssh -p 61000 bastion@$(infra/tofu.sh output -raw bastion_ip) (just cms-shell-prod uses it)"

# Remove the SSH bastion. Any infrastructure apply from main removes it too.
bastion-down:
    infra/tofu.sh destroy -target=scaleway_vpc_public_gateway_ip.bastion

# ── bootstrap (one-time, run from a fresh Scaleway account) ──────────────
#
# Order is documented in DEPLOY.md. Each recipe is idempotent / safe to
# re-run except where noted.

# Create the OpenTofu state bucket on Scaleway Object Storage, then the
# passphrase that encrypts the state.
# Requires AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY = your SCW access/secret key.
bootstrap-state: && state-passphrase
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ -z "${AWS_ACCESS_KEY_ID:-}" || -z "${AWS_SECRET_ACCESS_KEY:-}" ]]; then
      echo "ERROR: AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set."
      echo "       Use your Scaleway access key / secret key (same values as SCW_ACCESS_KEY / SCW_SECRET_KEY)."
      echo
      echo "  fish: set -x AWS_ACCESS_KEY_ID \$SCW_ACCESS_KEY"
      echo "        set -x AWS_SECRET_ACCESS_KEY \$SCW_SECRET_KEY"
      echo "  bash: export AWS_ACCESS_KEY_ID=\$SCW_ACCESS_KEY"
      echo "        export AWS_SECRET_ACCESS_KEY=\$SCW_SECRET_KEY"
      exit 1
    fi
    echo "About to create the OpenTofu state bucket:"
    echo "  endpoint: https://s3.fr-par.scw.cloud"
    echo "  bucket:   pfat-terraform"
    echo "  region:   fr-par"
    read -r -p "Proceed? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }
    aws --endpoint-url=https://s3.fr-par.scw.cloud s3 mb s3://pfat-terraform --region fr-par

# Create the passphrase that encrypts the OpenTofu state (infra/envs/prod/backend.tf),
# in Scaleway Secret Manager. Never replaces it: the state cannot be read without it.
state-passphrase:
    #!/usr/bin/env bash
    set -euo pipefail
    name=pfat-prod-state-passphrase
    # A failed listing stops here: it must not be taken for a missing secret.
    id=$(scw secret secret list project-id="${SCW_DEFAULT_PROJECT_ID:?}" name="$name" -o json | jq -r --arg n "$name" '[.[] | select(.name == $n)][0].id // empty')
    # Left without a version by a run that failed halfway: carry on. Anything else is kept.
    if [ -n "$id" ] && ! scw secret secret get "$id" -o json | jq -e '.version_count == 0' > /dev/null; then
      echo "$name exists: left as it is."
      exit 0
    fi
    [ -n "$id" ] || id=$(scw secret secret create name="$name" -o json | jq -er .id)
    # From a file: an argument would show in the process list.
    value=$(mktemp)
    trap 'rm -f "$value"' EXIT
    openssl rand -hex 32 > "$value"
    scw secret version create "$id" data=@"$value" > /dev/null
    # Protected: it can no longer be deleted.
    scw secret secret protect "$id" > /dev/null
    echo "$name created. Keep a copy in the team's password manager: \`just secrets-show state-passphrase\`."

# Back the production database up now, as each CMS deploy does before its
# migrations, and print how long it took. Expires after 14 days.
db-backup:
    .github/scripts/scw-db-backup.sh cms-prod cms "manual-$(date -u +%Y%m%dT%H%M%SZ)"

# Smoke tests of a CMS (.github/security.json): production by default, or a
# preview's URL. BUILD (sha-<commit>) also checks what /healthz/ serves.
smoke url="" build="":
    .github/security/smoke.sh "{{ if url == "" { `jq -r .production.url .github/security.json` } else { url } }}" "{{build}}"

# Tests of the security circuit's decisions (.github/security/security.py).
security-test:
    uv run -q --no-project --python 3.12 python -m unittest discover -s .github/security/tests

# What the security gate would say of pull request PR, computed here: reads it
# through the API and changes nothing (docs/security-updates.md).
security-check pr:
    #!/usr/bin/env bash
    set -euo pipefail
    sec() { uv run -q --no-project --python 3.12 python .github/security/security.py "$@"; }
    dir=$(mktemp -d)
    trap 'rm -rf "$dir"' EXIT
    lock=$(jq -r .ecosystem.lock .github/security.json)
    manifest=$(jq -r .ecosystem.manifest .github/security.json)
    read -r base head < <(gh pr view {{pr}} --json baseRefOid,headRefOid --jq '"\(.baseRefOid) \(.headRefOid)"')
    gh pr view {{pr}} --json files --jq '.files[].path' > "$dir/files.txt"
    gh api "repos/{owner}/{repo}/pulls/{{pr}}/commits" --paginate \
      --jq '.[] | {sha, author: .author.login, verified: .commit.verification.verified}' | jq -s . > "$dir/commits.json"
    raw() { gh api "repos/{owner}/{repo}/contents/$1?ref=$2" -H "Accept: application/vnd.github.raw"; }
    raw "$lock" "$base" > "$dir/base.lock"; raw "$lock" "$head" > "$dir/head.lock"
    raw "$manifest" "$base" > "$dir/base.toml"; raw "$manifest" "$head" > "$dir/head.toml"
    export GH_TOKEN="${GH_TOKEN:-$(gh auth token)}"
    sec advisories --lock "$dir/base.lock" --lock "$dir/head.lock" > "$dir/advisories.json"
    sec release-info --base-lock "$dir/base.lock" --head-lock "$dir/head.lock" > "$dir/releases.json"
    # The maintainers' signed checksums, as the gate verifies them (needs gpgv).
    mkdir -p "$dir/signed"
    sec signatures --base-lock "$dir/base.lock" --head-lock "$dir/head.lock" | jq -c '.[]' | while read -r sig; do
      pkg=$(jq -r .package <<< "$sig"); url=$(jq -r .url <<< "$sig")
      gpg --dearmor < "$(jq -r --arg p "$pkg" '.trusted[$p].signatures.keyring' .github/security.json)" > "$dir/keyring.gpg"
      curl -sSfL --max-time 30 -o "$dir/checksums.asc" "$url" &&
        gpgv --keyring "$dir/keyring.gpg" --status-fd 3 --output "$dir/signed/$pkg.txt" "$dir/checksums.asc" 3> "$dir/status" 2> /dev/null &&
        ! grep -qE '^\[GNUPG:\] (BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG) ' "$dir/status" &&
        [ "$(grep -c '^\[GNUPG:\] VALIDSIG ' "$dir/status")" = 1 ] &&
        awk '$2 == "VALIDSIG" { print $NF }' "$dir/status" > "$dir/signed/$pkg.fpr" || rm -f "$dir/signed/$pkg."*
    done
    sec eligibility --files "$dir/files.txt" --base-lock "$dir/base.lock" --head-lock "$dir/head.lock" \
      --base-manifest "$dir/base.toml" --head-manifest "$dir/head.toml" \
      --advisories "$dir/advisories.json" --releases "$dir/releases.json" --commits "$dir/commits.json" \
      --author "$(jq -r .authors.renovate .github/security.json)" --author "${SECURITY_APP_BOT_LOGIN:-pfat-securite[bot]}" \
      --signed-dir "$dir/signed"

# Run the security watch now, on GitHub (it opens issues and fix pull requests).
security-watch:
    gh workflow run security-watch.yml

# Print the password of the `preview` admin account of a pull request's preview
# (infra/envs/preview). The login is `preview`, at <preview URL>/cms-admin/.
preview-admin-password pr:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{justfile_directory()}}/infra/envs/preview"
    export AWS_ACCESS_KEY_ID="$SCW_ACCESS_KEY" AWS_SECRET_ACCESS_KEY="$SCW_SECRET_KEY"
    tofu init -input=false > /dev/null
    TF_WORKSPACE="pr-{{pr}}" tofu output -raw admin_password
    echo

# Print secrets of the stack as JSON, from Scaleway Secret Manager: those of
# infra/envs/prod/secrets.example.json, or the ones named.
#   just secrets-show > infra/envs/prod/secrets.json   (gitignored; delete it after secrets-push)
secrets-show *names:
    #!/usr/bin/env bash
    set -euo pipefail
    # For the file the output is redirected to.
    umask 077
    for name in {{ if names == "" { "$(jq -r 'keys[]' infra/envs/prod/secrets.example.json)" } else { names } }}; do
      scw secret version access-by-path secret-path=/ secret-name="pfat-prod-$name" revision=latest_enabled -o json |
        jq --arg n "$name" '{($n): (.data | @base64d | rtrimstr("\n"))}'
    done | jq -s add

# Create or update the secrets of the stack from a filled copy of
# secrets.example.json: one Secret Manager secret per key, named pfat-prod-<key>.
# A secret whose value is unchanged gets no new version. Then apply
# (`just deploy infrastructure`) for the containers to get the new values.
secrets-push file="infra/envs/prod/secrets.json":
    #!/usr/bin/env bash
    set -euo pipefail
    example=infra/envs/prod/secrets.example.json
    [ "$(jq -c 'keys' "$example")" = "$(jq -c 'keys' "{{file}}")" ] || { echo "{{file}}: keys differ from $example" >&2; exit 1; }
    value=$(mktemp)
    trap 'rm -f "$value"' EXIT
    for name in $(jq -r 'keys[]' "$example"); do
      secret="pfat-prod-$name"
      # With a final newline, which the stack trims: an empty value is still a version.
      jq -er --arg n "$name" '.[$n] | strings' "{{file}}" > "$value" || { echo "{{file}}: $name is not a string" >&2; exit 1; }
      if current=$(scw secret version access-by-path secret-path=/ secret-name="$secret" revision=latest_enabled -o json 2> /dev/null | jq -er '.data | @base64d') && [ "$current" = "$(cat "$value")" ]; then
        echo "  same    $secret"
        continue
      fi
      id=$(scw secret secret list project-id="${SCW_DEFAULT_PROJECT_ID:?}" name="$secret" -o json | jq -r --arg n "$secret" '[.[] | select(.name == $n)][0].id // empty')
      [ -n "$id" ] || id=$(scw secret secret create name="$secret" -o json | jq -er .id)
      scw secret version create "$id" data=@"$value" disable-previous=true > /dev/null
      echo "  pushed  $secret"
    done

# Push repo-level secrets used by the infrastructure plan (runs on PRs from
# any branch and can't read environment-scoped secrets). For the deploy
# workflows, use `just bootstrap-environments` instead - those secrets live
# on the cms / autodiag / alert-widget / climadiag GitHub Environments.
bootstrap-secrets:
    #!/usr/bin/env bash
    set -euo pipefail

    if ! command -v gh >/dev/null 2>&1; then
      echo "ERROR: gh CLI not found. Install it: https://cli.github.com/" >&2; exit 1
    fi
    if ! gh auth status >/dev/null 2>&1; then
      echo "ERROR: gh CLI not authenticated. Run: gh auth login" >&2; exit 1
    fi

    set_secret() {
      local name="$1" value="$2"
      if [[ -z "$value" ]]; then echo "  skip   $name (empty)"
      else printf '  set    %s\n' "$name"; gh secret set "$name" --body "$value" >/dev/null
      fi
    }

    echo "Repo: $(gh repo view --json nameWithOwner --jq '.nameWithOwner')"
    echo "Scope: repository (used by the infrastructure plan on PRs)."
    read -r -p "Push repo-level secrets? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }

    echo
    echo "── repo secrets ─────────────────────────────────────────────"
    set_secret SCW_ACCESS_KEY              "${SCW_ACCESS_KEY:-}"
    set_secret SCW_SECRET_KEY              "${SCW_SECRET_KEY:-}"
    set_secret SCW_DEFAULT_PROJECT_ID      "${SCW_DEFAULT_PROJECT_ID:-}"
    set_secret SCW_DEFAULT_ORGANIZATION_ID "${SCW_DEFAULT_ORGANIZATION_ID:-}"

    echo
    echo "Done. Run \`just bootstrap-environments\` next to push deploy-time secrets."

# Create (or update) the cms / autodiag / alert-widget / climadiag
# GitHub Environments and push the right secrets and variables to each. Reads
# SCW_* from your shell and cms_url / *_url from `tofu output`. The application
# secrets are not in GitHub: Scaleway Secret Manager holds them (DEPLOY.md).
# Restricts each environment to the `main` branch so only main-branch deploys
# can read them. Idempotent.
bootstrap-environments:
    #!/usr/bin/env bash
    set -euo pipefail

    if ! command -v gh >/dev/null 2>&1; then
      echo "ERROR: gh CLI not found. Install it: https://cli.github.com/" >&2; exit 1
    fi
    if ! gh auth status >/dev/null 2>&1; then
      echo "ERROR: gh CLI not authenticated. Run: gh auth login" >&2; exit 1
    fi

    REPO=$(gh repo view --json nameWithOwner --jq '.nameWithOwner')

    set_env_secret() {
      local env="$1" name="$2" value="$3"
      if [[ -z "$value" ]]; then echo "  skip   [$env] $name (empty)"
      else
        printf '  set    [%s] %s\n' "$env" "$name"
        gh secret set "$name" --env "$env" --body "$value" >/dev/null
      fi
    }
    set_env_variable() {
      local env="$1" name="$2" value="$3"
      if [[ -z "$value" ]]; then echo "  skip   [$env] $name (empty)"
      else
        printf '  set    [%s] %s = %s\n' "$env" "$name" "$value"
        gh variable set "$name" --env "$env" --body "$value" >/dev/null
      fi
    }
    create_env_main_only() {
      local env="$1"
      printf '  ensure %s (branch=main)\n' "$env"
      # PUT is idempotent. Pipe a real JSON body so the booleans get encoded
      # as booleans (gh api's -f always sends strings, and -F doesn't reach
      # into nested keys like deployment_branch_policy.protected_branches).
      printf '%s' '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' \
        | gh api -X PUT "repos/$REPO/environments/$env" --input - --silent
      # Wipe any existing branch policies, then add `main` only.
      gh api "repos/$REPO/environments/$env/deployment-branch-policies" \
        --jq '.branch_policies[].id' \
        | while read -r id; do
            [[ -n "$id" ]] && gh api -X DELETE \
              "repos/$REPO/environments/$env/deployment-branch-policies/$id" --silent
          done
      gh api -X POST "repos/$REPO/environments/$env/deployment-branch-policies" \
        -f name=main -f type=branch --silent || true
    }

    echo "Repo: $REPO"
    read -r -p "Create/update environments cms, autodiag, alert-widget, climadiag and push secrets? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }

    # Capture tofu outputs once. Empty strings are OK - set_env_variable skips.
    cms_url=""
    autodiag_url=""
    alert_widget_url=""
    climadiag_url=""
    if (infra/tofu.sh output -raw autodiag_url) >/dev/null 2>&1; then
      autodiag_url=$(infra/tofu.sh output -raw autodiag_url)
      alert_widget_url=$(infra/tofu.sh output -raw alert_widget_url)
      climadiag_url=$(infra/tofu.sh output -raw climadiag_url)
    else
      echo "  warn   tofu output unavailable - *_URL will be skipped."
      echo "         Run \`just tf-apply\`, then re-run this."
    fi
    if (infra/tofu.sh output -raw cms_url) >/dev/null 2>&1; then
      cms_url=$(infra/tofu.sh output -raw cms_url)
    else
      echo "  warn   tofu output unavailable - CMS_URL will be skipped."
      echo "         Run \`just tf-apply\`, then re-run this."
    fi

    echo
    echo "── cms environment ──────────────────────────────────────────"
    create_env_main_only cms
    set_env_secret   cms SCW_ACCESS_KEY         "${SCW_ACCESS_KEY:-}"
    set_env_secret   cms SCW_SECRET_KEY         "${SCW_SECRET_KEY:-}"
    set_env_secret   cms SCW_DEFAULT_PROJECT_ID "${SCW_DEFAULT_PROJECT_ID:-}"
    set_env_variable cms CMS_URL                "$cms_url"

    echo
    echo "── autodiag environment ─────────────────────────────────────"
    create_env_main_only autodiag
    set_env_secret   autodiag SCW_ACCESS_KEY    "${SCW_ACCESS_KEY:-}"
    set_env_secret   autodiag SCW_SECRET_KEY    "${SCW_SECRET_KEY:-}"
    set_env_variable autodiag SITE_URL          "$autodiag_url"

    echo
    echo "── alert-widget environment ─────────────────────────────────"
    create_env_main_only alert-widget
    set_env_secret   alert-widget SCW_ACCESS_KEY "${SCW_ACCESS_KEY:-}"
    set_env_secret   alert-widget SCW_SECRET_KEY "${SCW_SECRET_KEY:-}"
    # Same origin: the proxy sends /api/ to the CMS (no CORS).
    set_env_variable alert-widget API_BASE_URL   "/api"
    set_env_variable alert-widget SITE_URL       "$alert_widget_url"

    echo
    echo "── climadiag environment ────────────────────────────────────"
    create_env_main_only climadiag
    set_env_secret   climadiag SCW_ACCESS_KEY "${SCW_ACCESS_KEY:-}"
    set_env_secret   climadiag SCW_SECRET_KEY "${SCW_SECRET_KEY:-}"
    set_env_variable climadiag API_BASE_URL   "/api"
    set_env_variable climadiag SITE_URL       "$climadiag_url"

    echo
    echo "── tofu-apply environment ───────────────────────────────────"
    # Used by the infrastructure apply (infrastructure.yml).
    create_env_main_only tofu-apply
    set_env_secret   tofu-apply SCW_ACCESS_KEY              "${SCW_ACCESS_KEY:-}"
    set_env_secret   tofu-apply SCW_SECRET_KEY              "${SCW_SECRET_KEY:-}"
    set_env_secret   tofu-apply SCW_DEFAULT_PROJECT_ID      "${SCW_DEFAULT_PROJECT_ID:-}"
    set_env_secret   tofu-apply SCW_DEFAULT_ORGANIZATION_ID "${SCW_DEFAULT_ORGANIZATION_ID:-}"

    echo
    echo "── preview label (preview.yml) ──────────────────────────────"
    gh label create preview --description "Déploie une preview de cette PR" --force

    echo
    echo "Done. Verify in the GitHub UI:"
    echo "  https://github.com/$REPO/settings/environments"

# ── deploy (manual triggers) ─────────────────────────────────────────────

# One-time first image push for the CMS, once the registry exists and before
# the first full tf-apply: containers are created with this image.
# Requires SCW_SECRET_KEY in env (used as docker registry password).
deploy-cms-bootstrap:
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ -z "${SCW_SECRET_KEY:-}" ]]; then
      echo "ERROR: SCW_SECRET_KEY must be set in the environment."
      exit 1
    fi
    REGISTRY="rg.fr-par.scw.cloud"
    NAMESPACE="pfat"
    IMAGE="$REGISTRY/$NAMESPACE/cms:latest"
    echo "About to:"
    echo "  1. docker login $REGISTRY (user=nologin, password=\$SCW_SECRET_KEY)"
    echo "  2. docker buildx build --platform linux/amd64 --push -f apps/cms/Dockerfile -t $IMAGE ."
    read -r -p "Proceed? [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }
    echo "$SCW_SECRET_KEY" | docker login "$REGISTRY" --username nologin --password-stdin
    # The repository root as context: the Dockerfile copies packages/.
    docker buildx build --platform linux/amd64 --push -f apps/cms/Dockerfile -t "$IMAGE" .
    echo
    echo "Pushed: $IMAGE"
    echo "Then run: just tf-apply"

# Check and deploy one product (or all) with the cd.yml workflow on GitHub.
deploy product="all":
    #!/usr/bin/env bash
    set -euo pipefail
    gh workflow run cd.yml -f only={{product}}
    sleep 2
    URL=$(gh run list --workflow=cd.yml --limit 1 --json url --jq '.[0].url')
    echo "Triggered: $URL"

deploy-cms: (deploy "cms")
deploy-autodiag: (deploy "autodiag")
deploy-alert-widget: (deploy "alert-widget")
deploy-climadiag: (deploy "climadiag")

# Show tofu outputs + the last production runs.
status:
    #!/usr/bin/env bash
    set -euo pipefail
    echo "── tofu outputs ───────────────────────────────────────────────"
    (infra/tofu.sh output) || echo "(tofu output failed - did you run \`just tf-init\` + \`just tf-apply\`?)"
    echo
    echo "── last GitHub Actions runs ───────────────────────────────────"
    gh run list --workflow=cd.yml --limit 5 \
      --json status,conclusion,createdAt,url \
      --jq '.[] | "\(.status)/\(.conclusion // " - ")  \(.createdAt)  \(.url)"' \
      2>/dev/null || echo "(no runs yet)"

# Render infra/scalingo-proxy/servers.conf.erb and run `nginx -t` on it (nginx via nix).
proxy-check:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp=$(mktemp -d)
    (cd infra/scalingo-proxy && PORT=8080 CMS_HOST=cms.example erb servers.conf.erb) > "$tmp/servers.conf"
    printf 'pid %s/nginx.pid;\nerror_log stderr;\nevents {}\nhttp { access_log off; include %s/servers.conf; }\n' "$tmp" "$tmp" > "$tmp/nginx.conf"
    nix run nixpkgs#nginx -- -t -c "$tmp/nginx.conf" -p "$tmp" 2>&1 | grep -v 'could not open error log'
    rm -rf "$tmp"

# ── housekeeping ─────────────────────────────────────────────────────────

# Remove all build/test caches and node_modules. Forces a fresh `just install`.
clean:
    rm -rf node_modules apps/*/node_modules apps/*/dist packages/*/node_modules
    rm -rf apps/cms/.venv apps/cms/.pytest_cache apps/cms/.ruff_cache apps/cms/staticfiles
    find . -type d -name __pycache__ -prune -exec rm -rf {} +
