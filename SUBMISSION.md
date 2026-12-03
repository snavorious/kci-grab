# Submission notes: kci-grab

## 0. Why this, why now

This project started from a direct question asked of this session: "will
ArchiveBot actually ever reach the PDFs on kci.go.kr?" -- investigated by
hand against the real, live site rather than assumed either way. The
answer is no, for a structural reason fully traced and reproduced (see
`kcicore.py`'s module docstring and README's "How it works" for the full
detail): the download control is pure client-side JavaScript
(`onclick="fncDown('KCI_FI...')"`) that populates an initially-empty
hidden iframe at click time -- nothing a non-JS crawler like wget-lua
(what ArchiveBot's crawler actually is) can ever see in the page's own
static HTML, since the URL was never printed anywhere as an actual link.

Independent, historical corroboration found during the same
investigation: the ArchiveBot Viewer (https://archive.fart.website/
archivebot/viewer/) shows the only two ArchiveBot jobs ever run against
this specific download flow (2019) were single-URL manual submissions
targeting the exact intermediate/final URLs someone had to reverse-
engineer by hand -- not something ArchiveBot's recursive crawl ever
found on its own. A live, large (5.4+ GB WARC as of this writing)
recursive ArchiveBot job on this domain started 2026-11-30, but a
domain-wide Wayback CDX query for `kci.go.kr` filtered to
`mimetype:application/pdf` returns **zero results, ever** -- not one PDF
from this entire domain has ever made it into the Wayback Machine.

## 1. What this project is, in brief

Two repositories, the same two-stage shape every project in this warrior
family uses:

* `kci-items` (seeder): reads the site's own sitemap index
  (`/kciportal/ci/sitemap_kci_article.xml`, 39 child sitemaps) and emits
  every real article id it lists -- confirmed live, up to 50,000 per
  child sitemap, on the order of two million articles total, the largest
  corpus in this warrior family by a wide margin.
* `kci-grab` (this repo): consumes `article:<artiId>` items and archives
  each article's real bibliographic metadata plus, where available, its
  real PDF full text, by replicating the exact real request chain
  described above directly -- no browser, no JS engine, no session state
  at all needed.

## 2. The entire real gate, isolated by direct testing

Confirmed by repeated, deliberately-isolated live requests against the
real site (not inferred from documentation, since there is none public):

| Request | Cookie present? | Referer present? | Result |
|---|---|---|---|
| `poDownload.kci?...` | yes (real session) | no | **Fails** -- "direct viewing isn't possible" alert |
| `poDownload.kci?...` | no | yes (article page url) | **Succeeds** -- real PDF bytes |
| `poDownload.kci?...` | no | no | **Fails** -- same alert |

This means the gate is a pure `Referer` header check, nothing to do with
session/cookie state at all -- simpler than it first looks, but still a
real, deliberate check that a plain, unmodified `wget <url>` (and
ArchiveBot, which runs exactly that under the hood) could never pass
*even if it somehow had the URL*, because wget's own Referer header for
any URL is whatever page it found that URL linked FROM -- and this URL
is never linked from anywhere in the page's own static HTML in the first
place (see §0).

## 3. Test status

```
$ python3 tests/test_core.py      # 7 test functions, all pass
$ python3 tests/test_pipeline.py  # 8 test functions, all pass
```

(`kci-items` has its own `tests/test_items.py`, 3 test functions, all
pass.) All three suites are fully offline (mocked HTML responses, stubbed
seesaw) and pass on a fresh clone.

**Live-verified against the real site, not just unit-tested**:
`kcicore.archive_article()` was run directly against several real
articles during development -- `ART001664545` (a real paper with a real,
confirmed-downloadable 1.78 MB PDF), `ART000850832`/`ART000850833` (two
more real articles with real PDFs, different sizes), and
`ART000850834`/`ART000850835`/`ART000850836`/`ART000850837` (four real
articles confirmed to have no linked file at all, a real non-error
outcome). A nonexistent artiId (`ART999999999`) correctly returned
`not_found` via the site's own real "this paper does not exist" alert on
an HTTP 200 page. `kci_items.py --survey`-equivalent calls were run
directly against the live sitemap, confirming the 39-child-sitemap,
~50,000-url-each structure cited above.

**The actual, unmodified ArchiveTeam Warrior appliance (`run-warrior3`)
was run against this project, live, end to end** -- the same standard
this warrior family's other projects' SUBMISSION.md documents, reusing
the exact same mock-tracker/real-rsync-daemon harness. Only those
AT-infrastructure endpoints were mocked; the live kci.go.kr site was left
completely untouched. Three separate runs:

* `article:ART001664545` -- registered, archived (real 1.78 MB PDF
  fetched via the Referer-only request chain described above), uploaded
  a valid WARC via the real rsync daemon under the correct naming
  convention, got a tracker `done` confirmation.
* `article:ART000850834` -- same full cycle, correctly recorded as
  `archived_metadata_only_no_file` (`file_id: null`, `pdf_bytes: null`)
  since this real article has no linked file, counted as archived (its
  real metadata was captured) rather than a failure.
* `article:ART999999999` (nonexistent) -- correctly raised
  "all 1 sub-item(s) failed; first error: not found / deleted", which
  seesaw correctly treated as a failed item to retry/requeue, never a
  silent false success.

All WARCs confirmed via `warcio`'s own `ArchiveIterator` to carry proper
response/request record shapes, including a `request` record for the PDF
fetch that correctly shows the real `Referer: <article page url>` header
that made the fetch succeed -- the WARC itself documents exactly why the
request worked, not just that it did. The manifest's own `archiver`
field correctly reads `kci-grab/0.1 (warcio/1.8.2)` from the very first
run (no copied-template residue -- the bug this family's piapro-grab/
tianya-grab/newsmth-grab/ogauploader-grab validation rounds found and
fixed in themselves, checked for here from the start).

## 4. Still open

* **No real tracker, channel, or project id.** `kci-items`'s output is a
  seed file an ArchiveTeam admin (or any volunteer running their own
  tracker) would need to load into a real tracker queue.
* **Scale.** ~2 million articles will take real, sustained, distributed
  warrior effort -- this project's job was to make the pipeline correct
  and ready, not to run the full corpus alone.
* **Articles whose own publisher restricts the file** (a real, confirmed
  outcome distinct from "no file at all") are recorded as
  `archived_metadata_only_download_refused` rather than retried with any
  workaround -- there is none, and guessing at one would cross the
  "never bypass a real access control" line every project in this family
  holds.
