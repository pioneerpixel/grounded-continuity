# Grounded Continuity

A free, plain list of upcoming vendor deadlines for small offices. Every fact links to the vendor's own notice and is backed by a verbatim quote stored with the entry.

## Build

```
python -m pip install -r requirements.txt
python build.py            # writes dist/  (options: --today YYYY-MM-DD, --out PATH)
```

Entries live in `entries/<id>.json` and follow `schema/entry.schema.json`. The build fails, naming the file and problem, if any entry is invalid.

## Data format

Each entry is one file, `entries/<id>.json`, defined by the JSON Schema in `schema/entry.schema.json`. The `id` is also the entry's permanent URL, `/deadlines/<id>/`. Every fact field is backed by a verbatim vendor quote in `evidence`, with its URL and the date we read it. The full data set is published at `/deadlines.json`, and the schema at `/schema/entry.schema.json`.

## Test

```
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest                      # everything, including fetching every external link
python -m pytest -m "not network"     # offline
```

Missing sources and unevidenced fields show up as warnings, not failures.

## Add an entry

Use the `add-deadline` project skill (`.claude/skills/add-deadline/`). It refuses an entry without a vendor source URL, rebuilds, and opens a pull request.

## Deploy (Cloudflare Workers static assets, no Worker code)

Live at https://grounded-continuity.oglinuk.workers.dev. Cloudflare Workers Builds is connected to `main`:
- Build command: `pip install -r requirements.txt && python build.py`
- Deploy command: `npx wrangler deploy` (the default). It reads `wrangler.jsonc`, which serves `dist/` and uses `404.html` for unknown paths.
- Preview builds for other branches: off. Pull requests are tested by GitHub Actions instead.

Python 3.13 is read from `.python-version`. Don't add a `main` script to `wrangler.jsonc`, or `functions/`, `_worker.js` or `_routes.json`: requests to static assets are free and unlimited, but requests that run Worker code are billed. Free plan: 3,000 build minutes a month. Docs: [static assets](https://developers.cloudflare.com/workers/static-assets/), [Workers Builds](https://developers.cloudflare.com/workers/ci-cd/builds/), [deploy hooks](https://developers.cloudflare.com/workers/ci-cd/builds/deploy-hooks/). Backup host: Netlify, with the same build command and `dist` as the publish directory.

## One-time GitHub steps (after the repository exists)

1. **Ruleset on `main`:** require a pull request and both checks (`test`, `links`) to pass; block direct and force pushes.
2. **Auto-merge:** enable "Allow auto-merge" in the repository settings.
3. **Secret `CF_DEPLOY_HOOK`:** create a deploy hook named `nightly` on `main` in the Worker's settings (Settings, Builds, Deploy Hooks), then store its URL as an Actions secret with that name.

## If the nightly rebuild stops

GitHub switches off scheduled workflows in a public repository after 60 days with no activity. Re-check each entry's source monthly and commit the new `last_checked` (the tests warn after 45 days). To switch it back on: Actions, Nightly rebuild, **Enable workflow**, or `gh workflow enable nightly-rebuild.yml`.
