---
name: add-deadline
description: Add a new vendor deadline entry to the Grounded Continuity site. Use whenever the user wants to add, record or publish a new deadline, end-of-support date, retirement or vendor change to the list, even if they only paste a vendor link or say "add this one". Copies quotes from the vendor's page by script, refuses an entry whose facts, dates or quotes can't be confirmed on that page, rebuilds the site as a check, and opens a pull request that merges once the user has approved the claims.
---

# add-deadline

The site's promise is that every fact is traceable to the vendor's own words. Scripts enforce the parts a script can judge, so don't work around a refusal: fix the entry, or tell the user it can't be added. A rule that code can check belongs in `build.py` or `tools/check_quotes.py`, with a test. This file is for the steps, and for what takes judgement. If the owner's local planning notes exist in `private/`, they take precedence over the rules below, except that no note loosens a check.

| Checked by | What |
|---|---|
| `build.py`, on every build | The data format, official vendor domains, real dates. Each stated fact has a CONFIRMED quote. The entry's date, time (with its time zone) and other dates are written in those quotes, and our own sentences mention no other date. Of two conflicting dates, the earlier is listed. "What to do" names the vendor. |
| `tools/check_quotes.py`, when adding, on the pull request and every night | Each quote is on the page it cites, word for word. |
| The user, before merging | Each quote supports the claim above it, and small offices would care. |

## Rules the entry must follow

- **Sources:** official vendor pages only, on a domain listed in `site.json`. Community Q&A and forum pages on those domains don't count; the build rejects them.
- **Evidence:** research answers, summaries and search results are leads, not evidence, even when marked confirmed. Copy each quote from the vendor's page as printed by `python tools/check_quotes.py --text URL`. Don't shorten it, join two passages, or fix its grammar; use two quotes instead. Write a table row as `cell | cell | cell`, without skipping a column. Cite the page the quote is on, not a related one. A fact nobody has quoted yet stays `null` (or `[]`).
- **Archived copy:** if the Wayback Machine has a copy of the page that holds the quote, add it as `archive_url`. A page the script can't read needs one, because the copy is then the only proof.
- **Voice:** facts only. "What to do" paraphrases the vendor and names it ("Microsoft's notice says to…"); it is never our advice. No "you must", no urgency words, no exclamation marks. Explain a technical term in brackets only with the vendor's own wording. Say no more than the quote does: if it covers only some users, so does the claim.
- **Dates:** if vendor pages disagree, use the earliest date, say so in `date_note`, and keep every conflicting quote in `evidence`. A date such as 03/04/2027 can be read two ways, so find a page that spells it out.

## Steps

1. **Gather the facts** from the user or from research answers the user has supplied. Do not web-search unless the user asks. Needed at minimum: `id` (lowercase letters, digits, hyphens; becomes the permanent URL), `title` ("Product: what happens"), `kind` (`stops_working` or `support_ends`), `vendor`, `product`, `date` + `date_precision`, `what_breaks`, and **`source_url`**. Also write the two search fields, from facts already in the entry and in the same voice:
   - `search_title` (40 characters at most): what people would search for, such as "Windows Server 2016 end of support". No date; the build adds it.
   - `summary` (160 characters at most): one or two plain sentences on what the date means for an office. No date at the start; the build adds it. Name the everyday thing affected (a scanner, a phone, a tax form) when a vendor quote supports it.
2. **If there is no source URL, stop.** Tell the user the entry can't be added yet. If the script prints a research task (step 4), show it so they can get the source. Do not write the file.
3. **Read each vendor page** with `python tools/check_quotes.py --text URL` and copy the quotes from its output. Look on the page for a later postponement or a second date.
4. **Write the draft** as JSON with every key in `schema/entry.schema.json`, including `search_title` and `summary` (use `null` / `[]` for unknowns) to a scratch file, then run:
   ```
   python .claude/skills/add-deadline/scripts/add_deadline.py DRAFT.json --sheet SHEET.md
   ```
   It refuses a missing source, an existing id, anything `build.py` rejects, and any quote it can't confirm on the page at that moment. For a missing quote it prints the closest text on the page. Only then does it write `entries/<id>.json`, with today as `last_checked` and `retrieved_on`, and do a trial build into a temporary folder. If the owner keeps a research-task template locally in `private/`, it also prints that template filled in for a missing source or gap. Fix whatever it reports and re-run.
5. **Run the tests offline:** `python -m pytest -m "not network"`. Report failures plainly.
6. **Open a pull request,** with the review sheet as its text. `main` only accepts pull requests whose checks pass:
   ```
   git switch -c add-<id>
   git add entries/<id>.json
   git commit -m "Add deadline: <title>"
   git push -u origin add-<id>
   gh pr create --title "Add deadline: <title>" --body-file SHEET.md
   ```
7. **Show the user the review sheet** with the PR link and any fields still pending, and ask whether each quote supports its claim. Say which claims you find weak. Only when they approve, run `gh pr merge --auto --squash`.

To change an existing entry, edit its file. If the vendor has reworded something we quote, quote the new wording; keep the old quote only under `changes`, with an `archive_url` and `"replaced": true`. Then run `python tools/check_quotes.py --strict <id>` and follow steps 5 to 7. If a guide in `guides/` quotes wording that has changed, the build fails and names the line: show the user, who writes the guides.

CI (`.github/workflows/ci.yml`) runs the same checks again on the pull request; Cloudflare deploys after merge. Each night, `nightly-rebuild.yml` re-reads every page, and its `quotes` job fails when a vendor has reworded or removed one.
