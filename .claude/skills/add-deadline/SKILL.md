---
name: add-deadline
description: Add a new vendor deadline entry to the Grounded Continuity site. Use whenever the user wants to add, record or publish a new deadline, end-of-support date, retirement or vendor change to the list, even if they only paste a vendor link or say "add this one". Writes a schema-valid entries/<id>.json, refuses a new entry that has no vendor source URL, rebuilds the site as a check, and opens a pull request with auto-merge.
---

# add-deadline

The site's promise is that every fact is traceable to the vendor's own words. This skill protects that promise: it only writes entries in the exact data format (`schema/entry.schema.json`), and it will not create a new entry without a source URL. If the owner's local planning notes exist in `private/`, they take precedence over the summary below.

## Rules the entry must follow

- **Sources:** official vendor pages only, on a domain listed in `site.json`. Community Q&A and forum pages on those domains don't count; the build rejects them.
- **Evidence:** each `evidence` item is a verbatim vendor quote marked CONFIRMED, with its URL. Never paraphrase inside a quote, and never fill a gap from memory. A fact nobody has quoted yet stays `null` (or `[]`). The site turns each quote into a link that highlights those words on the vendor's page, so copy them exactly as shown there. If the Wayback Machine has a copy of the page that holds the quote, add it as `archive_url`.
- **Voice:** facts only. "What to do" paraphrases the vendor and names it ("Microsoft's notice says to…"); it is never our advice. No "you must", no urgency words, no exclamation marks. Explain a technical term in brackets only with the vendor's own wording.
- **Dates:** if vendor pages disagree, use the earliest date, say so in `date_note`, and keep every conflicting quote in `evidence`.

## Steps

1. **Gather the facts** from the user or from research answers the user has supplied. Do not web-search unless the user asks. Needed at minimum: `id` (lowercase letters, digits, hyphens; becomes the permanent URL), `title` ("Product: what happens"), `kind` (`stops_working` or `support_ends`), `vendor`, `product`, `date` + `date_precision`, `what_breaks`, and **`source_url`**. Also write the two search fields, from facts already in the entry and in the same voice:
   - `search_title` (40 characters at most): what people would search for, such as "Windows Server 2016 end of support". No date; the build adds it.
   - `summary` (160 characters at most): one or two plain sentences on what the date means for an office. No date at the start; the build adds it. Name the everyday thing affected (a scanner, a phone, a tax form) when a vendor quote supports it.
2. **If there is no source URL, stop.** Tell the user the entry can't be added yet. If the script prints a research task (step 3), show it so they can get the source. Do not write the file.
3. **Write the draft** as JSON with every key in `schema/entry.schema.json`, including `search_title` and `summary` (use `null` / `[]` for unknowns) to a scratch file, then run:
   ```
   python .claude/skills/add-deadline/scripts/add_deadline.py DRAFT.json
   ```
   The script refuses a missing source URL or an existing id, validates with the same rules as `build.py`, writes `entries/<id>.json`, and does a trial build into a temporary folder. If the owner keeps a research-task template locally in `private/`, it also prints that template filled in for this entry. Fix whatever it reports and re-run. Set `last_checked` to the date the source was checked whenever `source_url` is set.
4. **Run the tests offline:** `python -m pytest -m "not network"`. Report failures plainly.
5. **Open a pull request.** `main` only accepts pull requests whose checks pass:
   ```
   git switch -c add-<id>
   git add entries/<id>.json
   git commit -m "Add deadline: <title>"
   git push -u origin add-<id>
   gh pr create --fill
   gh pr merge --auto --squash
   ```
6. **Show the user** the entry id, the PR link, and any fields still pending.

CI (`.github/workflows/ci.yml`) decides whether the PR merges; Cloudflare deploys after merge.
