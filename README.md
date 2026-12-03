# kci-grab

An ArchiveTeam-style warrior pipeline for
[kci.go.kr](https://www.kci.go.kr/) (KCI, Korea Citation Index), a Korean
government bibliographic database run by the National Research Foundation
of Korea. Companion seeder: `kci-items`. This is a new, independent
project proposal -- it has not gone through ArchiveTeam's review process.

## Why this, why now

This project started from a direct question: **will ArchiveBot's own
recursive crawl of kci.go.kr ever actually reach the real PDFs?** -- not
assumed, investigated by hand against the real, live site. The answer is
no, confirmed two ways:

* **Mechanism, reproduced directly.** An article's "download" control is
  not a link -- it's `onclick="fncDown('KCI_FI001664545')"`, a JavaScript
  function that, at click time, sets a hidden, empty iframe's `src`
  (`<iframe name="orteDownFrame" src="" style="display:none;">`) to a URL
  that itself just 302-redirects to the real file. None of this is
  visible anywhere in the page's own static HTML -- the iframe ships with
  an empty `src`, not a pre-filled one -- so a non-JS crawler like
  wget-lua (what ArchiveBot's crawler actually is) has no way to discover
  the download URL at all, since it was never printed into the page as a
  URL, only as a JS string literal inside an `onclick` attribute.
* **Historical confirmation.** The only two ArchiveBot jobs ever run
  against this specific download flow (2019, found via the ArchiveBot
  Viewer) were single-URL manual submissions targeting the exact
  intermediate/final URLs by hand -- someone had to reverse-engineer the
  JS and feed ArchiveBot the resulting URLs directly, not something its
  recursive crawl found. A live, large (5.4+ GB WARC so far) recursive
  ArchiveBot job on this domain started 2026-11-30, but a domain-wide
  Wayback CDX query for `kci.go.kr` filtered to `mimetype:application/pdf`
  returns **zero results, ever** -- not one PDF from this domain has made
  it into the Wayback Machine in its entire history.

This project exists because the real gate, once traced, turns out to be
small and mechanically reproducible (see "How it works" below) -- just
not something a generic recursive crawler can ever stumble into on its
own.

## Scope

Every article's real bibliographic metadata (title, every author, journal,
year, volume, issue, pages, ISSN, DOI, keywords -- via the page's own
standard, Google-Scholar-style `citation_*` `<meta>` tags) and, where the
page reports one, its real PDF full text. No login needed for either.
`robots.txt` Disallows everything for every user agent except Googlebot;
ArchiveTeam's own long-standing policy (see "Obstacles" on the wiki) is
that robots.txt does not bind archival preservation crawling the way it
binds commercial/SEO crawlers, so this project does not consult it, the
same convention every project in this warrior family follows.

External links found in an article's own keywords are also collected
(`outlinks` -- candidates for ArchiveTeam's **URLs** project, tracker
`urls`, IA collection `archiveteam_urls` -- not the older, unrelated
URLTeam project -- see `kcicore.extract_outlinks()`). ArchiveTeam's real,
official `*-grab` projects feed these into the URLs project
automatically, at archive time, via a live backfeed API
(`POST https://v1.api.tracker.archiveteam.org/backfeed/legacy/<key>`, confirmed
directly from `deviantart-grab`/`reddit-grab`/`subscene-grab`/
`bufftoon-grab`/`youtube-grab`'s own source) -- this pipeline implements
the identical mechanism (`warcutil.submit_backfeed()`, wired in via
`KCI_URLS_BACKFEED_KEY`), but ships it **off by default**, because `<key>`
is a project-and-queue-specific credential only ArchiveTeam issues once a
project is actually registered, and this one isn't.

## How it works

Traced live against the real site, not guessed:

```
GET /kciportal/ci/sereArticleSearch/ciSereArtiView.kci
    ?sereArticleSearchBean.artiId=<artiId>        one article's metadata
GET /kciportal/co/download/popup/poDownload.kci
    ?storFileBean.orteFileId=<orteFileId>         the real PDF bytes --
                                                   but ONLY with a
                                                   `Referer` header set
```

**The entire real gate, confirmed by direct, isolated, repeated testing**:
`poDownload.kci` checks the request's `Referer` header, nothing else --
not a session cookie (tested explicitly: cookies present with no Referer
still fails; a correct Referer with zero cookies at all still succeeds).
With `Referer` set to the article page's own URL, the real PDF comes back
directly, no intermediate iframe hop needed (confirmed: that hop is a
302-redirect to the exact same final URL, so this pipeline skips it).
Without any Referer, the response is a real HTTP 200 whose entire body is
a JavaScript alert reading "원문 직접 열람이 불가능합니다" ("direct
viewing of the original isn't possible") plus `history.back()`.

A nonexistent `artiId` returns a real HTTP 200 (the generic KCI homepage
title) whose body is just a JS alert reading "해당 논문이 존재하지
않습니다" ("this paper does not exist") -- the same "always 200"
anti-pattern this warrior family's gaia-grab/newsmth-grab siblings
already found and fixed in their own code, checked for here from the
start. Some real articles have no linked file at all (no `fncDown()`
control present) -- recorded as metadata-only, not an error. Some real
articles' own publisher restricts the specific file even though the page
reports one -- the PDF fetch then returns the same "direct viewing isn't
possible" refusal even with a correct Referer, recorded as metadata-only
too, never retried with a guessed workaround (the same "never bypass a
real access control" rule every project in this family follows).

Article ids are not discovered by this pipeline itself -- see
`kci-items`'s README for how the site's own complete, authoritative
sitemap is used instead of any kind of search/browse walk.

### Before you run this: concurrency and IP visibility

Running this exposes your IP to kci.go.kr and to whatever tracker/rsync
target you configure, same as any crawler. Given the real scale (~2
million article ids confirmed reachable live via the site's own sitemap
index, 39 child sitemaps of up to 50,000 urls each, as of 2026-12-03),
this is explicitly meant to run at real warrior concurrency across many
volunteers, not complete on one machine.

## Setup instructions

### Docker (recommended)

```
docker build -t kci-grab .
docker run kci-grab --concurrent 2 YOURNICKHERE
```

### Without Docker

```
pip install -r requirements.txt
python3 -c "import sysconfig,shutil; p=sysconfig.get_paths()['purelib']; \
  shutil.copy('_py310_compat.py', p); \
  open(p+'/_py310_compat.pth','w').write('import _py310_compat')"
run-pipeline --concurrent 2 pipeline.py YOURNICKHERE
```

### Optional: live outlinks submission to ArchiveTeam's URLs project

Unset by default -- outlinks stay sidecar/WARC-only. If this project is
ever registered with ArchiveTeam and issued its own backfeed key for the
URLs project's queue (see "Scope" above for what that key actually is and
why a real one can't be hardcoded here), set it to turn on live,
per-batch submission:

```
export KCI_URLS_BACKFEED_KEY="urls-the-real-key-archiveteam-issued-this-project"
```

Never set this to another project's real key (e.g. deviantart-grab's own,
visible in its public source) -- that submits this project's discovered
outlinks into a live production queue under someone else's project
identity, without authorization.

## Tests

```
pip install warcio zstandard
python3 tests/test_core.py tests/test_pipeline.py
```

Fully offline (mocked HTML responses, stubbed seesaw).

## Other problems

* **Scale.** ~2 million articles is, by a wide margin, the largest corpus
  in this warrior family. Not every article has a linked file (a real,
  confirmed-live, non-error outcome this pipeline records plainly rather
  than treating as a failure), so the real PDF count will be some
  unknown fraction of that.
* **Language.** All error/refusal detection is matched against the exact
  real Korean strings the site itself uses, not a translation or a
  guess -- see `kcicore.py`'s own regexes.
* **No real tracker, channel, or project id.** `kci-items`'s output is a
  seed file an ArchiveTeam admin (or any volunteer running their own
  tracker) would need to load into a real tracker queue.

## License

MIT.
