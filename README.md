# Grounded Continuity

A free, plain list of upcoming vendor deadlines for small offices. Every fact links to the vendor's own notice and is backed by a verbatim quote stored with the entry.

## Build

```
python -m pip install -r requirements.txt
python build.py            # writes dist/  (options: --today YYYY-MM-DD, --out PATH)
```

Entries live in `entries/<id>.json` and follow `schema/entry.schema.json`. The build fails, naming the file and problem, if any entry is invalid.

## Search

`site.json` holds `base_url` (every absolute URL is built from it), `repo_url`, the home page's title and description, `verification` codes for Google Search Console and Bing Webmaster Tools, and `data_license_url` (`null` until a licence is chosen). An entry's optional `search_title` and `summary` make its page title and description; its date is added by the build. The build also writes `sitemap.xml`, `robots.txt` and `_redirects`, and copies the icons and `og.png` from `static/`. Cloudflare Web Analytics is on for the Pages project and counts page views without cookies.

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

## Deploy (Cloudflare Pages, static files only)

Live at https://groundedcontinuity.pages.dev (the domain in the schema's `$id`). The Cloudflare Pages project `groundedcontinuity` is connected to `main`:
- Build command: `python build.py`. Pages installs `requirements.txt` first.
- Build output directory: `dist`. Pages serves `dist/404.html` for unknown paths.
- Environment variable `PYTHON_VERSION=3.13`.
- Preview builds for other branches: off. GitHub Actions tests pull requests instead.

Don't add `functions/`, `_worker.js`, `_routes.json` or a Wrangler config. Requests to static files are free and unlimited, but requests that run Functions are billed. Free plan: 500 builds a month. Docs: [Pages build configuration](https://developers.cloudflare.com/pages/configuration/build-configuration/), [deploy hooks](https://developers.cloudflare.com/pages/configuration/deploy-hooks/). Backup host: Netlify, with the same build command and `dist` as the publish directory.

## One-time GitHub steps (after the repository exists)

1. **Ruleset on `main`:** require a pull request and both checks (`test`, `links`) to pass; block direct and force pushes.
2. **Auto-merge:** enable "Allow auto-merge" in the repository settings.
3. **Secret `CF_DEPLOY_HOOK`:** create a deploy hook named `nightly` on `main` in the Pages project's settings (Settings, Builds, Deploy hooks), then store its URL as an Actions secret with that name.

## If the nightly rebuild stops

GitHub switches off scheduled workflows in a public repository after 60 days with no activity. Re-check each entry's source monthly and commit the new `last_checked` (the tests warn after 45 days). To switch it back on: Actions, Nightly rebuild, **Enable workflow**, or `gh workflow enable nightly-rebuild.yml`.
