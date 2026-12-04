"""kcicore.py - archives one KCI (Korea Citation Index, kci.go.kr -- a
Korean government bibliographic database run by the National Research
Foundation of Korea) article's metadata and, where available, its real
PDF full text, via plain unauthenticated HTTP requests -- no browser, no
login, no session needed.

Why this, why now: this project started from a direct question -- "will
ArchiveBot ever actually reach the PDFs on this site?" -- investigated by
hand against the real, live site rather than guessed. The answer is no,
and the mechanism is fully traced below.

Traced live, not guessed:

  GET /kciportal/ci/sereArticleSearch/ciSereArtiView.kci
      ?sereArticleSearchBean.artiId=<artiId>
                                        one article's metadata page.
                                        Real, standard Google-Scholar-style
                                        `citation_*` <meta> tags (title,
                                        authors, journal, year, volume,
                                        issue, pages, ISSN, DOI, keywords)
                                        -- confirmed live against a real
                                        article. A nonexistent artiId
                                        returns a real HTTP 200 (the
                                        generic KCI homepage title) whose
                                        body is just a JS alert saying
                                        "해당 논문이 존재하지 않습니다"
                                        ("this paper does not exist") --
                                        the same "always 200" anti-pattern
                                        this warrior family's gaia-grab/
                                        newsmth-grab siblings already
                                        found and fixed in their own code,
                                        checked for here from the start.

  GET /kciportal/co/download/popup/poDownload.kci
      ?storFileBean.orteFileId=<orteFileId>
                                        the article's real PDF bytes --
                                        but ONLY when the request's own
                                        `Referer` header is set to (any
                                        page on) kci.go.kr. Confirmed live
                                        by direct, repeated, isolated
                                        testing: with a matching Referer
                                        and NO cookies at all, this
                                        returns a real 200 with real PDF
                                        bytes; with no Referer at all
                                        (cookies present or not -- tested
                                        both ways), it returns a 200
                                        containing only a JS alert saying
                                        "원문 직접 열람이 불가능합니다"
                                        ("direct viewing of the original
                                        isn't possible") plus
                                        `history.back()`. This is a pure
                                        Referer check, not session/cookie
                                        state -- simpler than it first
                                        looks, but still a real, deliberate
                                        gate a plain `wget <url>` (and
                                        ArchiveBot, which runs exactly
                                        that) will never pass, since
                                        wget's own default Referer header
                                        is whatever REFERRED it to this
                                        url in the FIRST place, and this
                                        url never appears anywhere in the
                                        real page's own HTML for wget to
                                        have been referred BY.

The real, root cause ArchiveBot can never reach these PDFs on its own:
the article page's "download" control is not a link at all --
`onclick="fncDown('KCI_FI001664545')"` -- a JavaScript function that, at
CLICK time, sets a hidden, empty iframe's `src`
(`<iframe name="orteDownFrame" src="" style="display:none;">`) to an
intermediate URL that itself just 302-redirects to the real
`poDownload.kci` url above (confirmed live: the intermediate iframe hop
is not even required -- `poDownload.kci` accepts the article page itself
as a valid Referer directly, skipping that hop entirely, which is what
this module does). None of this is visible anywhere in the page's own
static HTML (the iframe's `src` is empty, not pre-filled) -- a non-JS
crawler like wget-lua (what ArchiveBot's crawler actually is) has
structurally no way to discover this URL by parsing the page, since it
was never printed into the page as a URL at all, only as a JS string
literal inside an `onclick` attribute. Historical confirmation: the only
two ArchiveBot jobs ever run against this specific download flow (2019)
were single-URL manual submissions targeting the exact intermediate/final
URLs by hand -- not something ArchiveBot's own recursive crawl found.

`robots.txt` Disallows everything for every user agent except Googlebot;
ArchiveTeam's own long-standing policy (see "Obstacles" on the wiki) is
that robots.txt does not bind archival preservation crawling the way it
binds commercial/SEO crawlers, so this project does not consult it, the
same convention every project in this warrior family follows.
"""
import html
import http.client
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import warcutil

BASE = "https://www.kci.go.kr"
_INTERNAL_DOMAINS = ("kci.go.kr",)
_OUTLINK_RE = re.compile(r'https?://[^\s<>"\')\]]+')
UA = ("Mozilla/5.0 (compatible; kci-grab/1.0; "
     "+https://github.com/snavorious/kci-grab)")

ARTICLE_URL_FMT = (BASE + "/kciportal/ci/sereArticleSearch/ciSereArtiView.kci"
                   "?sereArticleSearchBean.artiId=%s")
DOWNLOAD_URL_FMT = (BASE + "/kciportal/co/download/popup/poDownload.kci"
                    "?storFileBean.orteFileId=%s")

NOT_FOUND_RE = re.compile(r"해당 논문이 존재하지 않습니다")
DOWNLOAD_REFUSED_RE = re.compile(r"원문 직접 열람이 불가능합니다")
FNCDOWN_RE = re.compile(r"fncDown\('([^']+)'\)")
TITLE_RE = re.compile(r"<title>([^<]*)</title>")
CITATION_META_RE = re.compile(
    r'<meta name="citation_([a-z_]+)"\s+content="([^"]*)"\s*/?>')


def http_get(url, headers=None, retries=4, timeout=60, backoff=3.0):
    """GET returning (status, body_bytes, headers_dict, text). Never
    raises on a plain HTTP error status -- only on a genuine network
    failure after retries."""
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_line = "GET %s HTTP/1.1" % path
    request_headers = ([("Host", parsed.netloc)] + list(hdrs.items())
                       + [("Accept-Encoding", "identity"), ("Connection", "close")])

    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            try:
                resp = urllib.request.urlopen(req, timeout=timeout)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                body = resp.read()
                status = resp.code if hasattr(resp, "code") else resp.status
                hd = dict(resp.headers)
                reason = getattr(resp, "reason", "") or ""
                lines = ["HTTP/1.1 %s %s" % (status, reason)]
                for k, v in resp.headers.items():
                    lines.append("%s: %s" % (k, v))
                hd["__raw_head__"] = ("\r\n".join(lines) + "\r\n\r\n").encode(
                    "utf-8", "replace")
                hd["__request_line__"] = request_line
                hd["__request_headers__"] = request_headers
                try:
                    hd["__ip__"] = resp.fp.raw._sock.getpeername()[0]
                except Exception:
                    hd["__ip__"] = None
                ctype = hd.get("Content-Type", "")
                text = (body.decode("utf-8", "replace")
                       if "text" in ctype or "html" in ctype else None)
                return status, body, hd, text
        except (urllib.error.URLError, TimeoutError, OSError,
               http.client.HTTPException) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(backoff * (attempt + 1))
    raise last_exc


def _record(warc, rtype, url, body, hdrs, ctype="text/html; charset=UTF-8"):
    if warc is None:
        return None
    return warc.write_record(rtype, url, body, ctype,
                             http_head=hdrs.get("__raw_head__"),
                             ip=hdrs.get("__ip__"),
                             request_line=hdrs.get("__request_line__"),
                             request_headers=hdrs.get("__request_headers__"))


def parse_article_page(html_text):
    """Metadata dict from one article's `citation_*` <meta> tags, or None
    if the page doesn't look like a real article page at all (should not
    happen for a real artiId that passed the not-found check)."""
    m = TITLE_RE.search(html_text)
    if not m:
        return None
    meta = {"title": None, "authors": [], "journal": None, "year": None,
           "volume": None, "issue": None, "firstpage": None,
           "lastpage": None, "publisher": None, "doi": None, "issn": None,
           "keywords": None, "language": None}
    for field, value in CITATION_META_RE.findall(html_text):
        value = html.unescape(value).strip()
        if field == "author":
            meta["authors"].append(value)
        elif field == "title":
            meta["title"] = value
        elif field == "journal_title":
            meta["journal"] = value
        elif field == "publication_date":
            meta["year"] = value
        elif field == "volume":
            meta["volume"] = value
        elif field == "issue":
            meta["issue"] = value
        elif field == "firstpage":
            meta["firstpage"] = value
        elif field == "lastpage":
            meta["lastpage"] = value
        elif field == "publisher":
            meta["publisher"] = value
        elif field == "doi":
            meta["doi"] = value
        elif field == "issn":
            meta["issn"] = value
        elif field == "keywords":
            meta["keywords"] = value
        elif field == "language":
            meta["language"] = value
    return meta


def extract_outlinks(texts):
    """Same convention as this warrior family's tstorage.info/bowlroll.net/
    deviantart.com siblings: external links found in whatever free text a
    page exposes -- candidates for ArchiveTeam's URLs project (tracker
    `urls`; NOT the unrelated URLTeam project). Collected only; getting
    them INTO that project automatically needs a project-specific backfeed
    key this project doesn't have -- see warcutil.submit_backfeed's
    docstring and pipeline.py's KCI_URLS_BACKFEED_KEY."""
    seen, out = set(), []
    for text in texts:
        if not text:
            continue
        for url in _OUTLINK_RE.findall(text):
            url = url.rstrip(").,;:!?’'\"")
            # A real, confirmed live crash found on this warrior family's
            # newsmth-grab sibling: some real free text produces a
            # URL-shaped substring urlsplit() raises ValueError on
            # ("Invalid IPv6 URL") rather than just finding no hostname.
            # Never let failing to extract one outlink abort the whole
            # archive.
            try:
                host = (urllib.parse.urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host or any(host == d or host.endswith("." + d)
                              for d in _INTERNAL_DOMAINS):
                continue
            if url not in seen:
                seen.add(url)
                out.append(url)
    return out


def write_outlinks_sidecar(page_url, outlinks, out_dir, name_prefix, warc):
    if not outlinks:
        return
    path = os.path.join(out_dir, name_prefix + ".outlinks.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(outlinks) + "\n")
    if warc:
        body = ("\n".join(outlinks) + "\n").encode("utf-8")
        warc.write_record("resource", page_url + "#outlinks.txt", body,
                          "text/plain")


def archive_article(arti_id, out_dir=None, warc=None, delay=0.0, log=print):
    """Archive one article: its metadata page, and its real PDF full text
    when the page reports one available. The PDF fetch sets `Referer` to
    the article page's own url -- see this module's docstring for why
    that single header is the entire gate, confirmed live, and why
    ArchiveBot's own recursive crawl can never discover or pass it on its
    own."""
    rec = {"id": arti_id, "status": None, "page_url": None, "meta": None,
          "file_id": None, "pdf_bytes": None, "outlinks": []}
    page_url = ARTICLE_URL_FMT % arti_id
    rec["page_url"] = page_url
    status, body, hdrs, text = http_get(page_url)
    _record(warc, "response", page_url, body, hdrs)
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec
    if text and NOT_FOUND_RE.search(text):
        rec["status"] = "not_found"
        return rec

    meta = parse_article_page(text)
    if not meta:
        rec["status"] = "unparseable"
        return rec
    rec["meta"] = meta
    log("%s: %s" % (arti_id, meta["title"]))

    m = FNCDOWN_RE.search(text)
    if not m:
        rec["status"] = "archived_metadata_only_no_file"
        rec["outlinks"] = extract_outlinks([meta.get("keywords")])
        if out_dir:
            write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                                  "article_%s" % arti_id, warc)
        return rec
    file_id = m.group(1)
    rec["file_id"] = file_id

    if delay:
        time.sleep(delay)
    download_url = DOWNLOAD_URL_FMT % file_id
    dstatus, dbody, dhdrs, dtext = http_get(
        download_url, headers={"Referer": page_url})
    ctype = dhdrs.get("Content-Type", "")
    if dstatus == 200 and "pdf" in ctype.lower():
        _record(warc, "response", download_url, dbody, dhdrs, ctype)
        rec["pdf_bytes"] = len(dbody)
        rec["status"] = "archived"
    elif dstatus == 200 and dtext and DOWNLOAD_REFUSED_RE.search(dtext):
        # A real, confirmed-live outcome: some articles' own publishers
        # restrict a specific file even though the page otherwise reports
        # one -- recorded as metadata-only, never retried with a guessed
        # workaround (there is none; this is the site's own real access
        # control, the same "never bypass an access control" rule every
        # project in this family follows for gated content).
        _record(warc, "response", download_url, dbody, dhdrs, "text/html")
        rec["status"] = "archived_metadata_only_download_refused"
    else:
        _record(warc, "response", download_url, dbody, dhdrs,
               ctype or "application/octet-stream")
        rec["status"] = "archived_metadata_only_download_%d" % dstatus

    rec["outlinks"] = extract_outlinks([meta.get("keywords")])
    if out_dir:
        write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                              "article_%s" % arti_id, warc)
    return rec
