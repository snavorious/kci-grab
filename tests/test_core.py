#!/usr/bin/env python3
"""Unit tests for kcicore.py (no network needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import kcicore
import warcutil
from warcutil import WarcWriter

# Trimmed but structurally real HTML, matching what kci.go.kr's own pages
# actually render -- see kcicore.py's module docstring for where this was
# confirmed live.
FAKE_ARTICLE_PAGE = (
    '<html><head><title>Computer Graphics</title>'
    '<meta name="citation_journal_title" content="Journal of the Korea '
    'Computer Graphics Society"/>'
    '<meta name="citation_publication_date" content="2012"/>'
    '<meta name="citation_issn" content="1975-7883"/>'
    '<meta name="citation_volume" content="18"/>'
    '<meta name="citation_issue" content="2"/>'
    '<meta name="citation_firstpage" content="17"/>'
    '<meta name="citation_lastpage" content="33"/>'
    '<meta name="citation_publisher" content="Korea Computer Graphics '
    'Society"/>'
    '<meta name="citation_doi" content="10.15701/kcgs.2012.18.2.17"/>'
    '<meta name="citation_title" content="Computer Graphics"/>'
    '<meta name="citation_author" content="Sung-Eui Yoon"/>'
    '<meta name="citation_author" content="Seungyong Lee"/>'
    '<meta name="citation_keywords" content="geometry;animation"/>'
    '<meta name="citation_language" content="kr"/>'
    '</head><body>'
    '<a href="javascript:void(0);" onclick="fncDown(\'KCI_FI001664545\');">'
    'Download</a>'
    '<iframe name="orteDownFrame" src="" style="display:none;"></iframe>'
    '</body></html>'
)

FAKE_ARTICLE_PAGE_NO_FILE = (
    '<html><head><title>A Theory Paper With No File</title>'
    '<meta name="citation_title" content="A Theory Paper With No File"/>'
    '<meta name="citation_journal_title" content="Some Journal"/>'
    '</head><body>no download link here</body></html>'
)

FAKE_NOT_FOUND_PAGE = (
    '<html><head><title>한국학술지인용색인</title></head><body>'
    '<script>alert(" 해당 논문이 존재하지 않습니다.관리자에게 문의하세요.");'
    'history.back();</script></body></html>'
)

FAKE_DOWNLOAD_REFUSED_PAGE = (
    '<html><head><title></title></head><body>'
    '<script>alert(" 원문 직접 열람이 불가능합니다.\\n KCI 홈페이지에서 '
    '열람하세요.");history.back();</script></body></html>'
)

FAKE_PDF_BYTES = b"%PDF-1.6\n%fake pdf bytes for testing\n"


def _fake_response(status, body, extra_headers=None):
    if isinstance(body, str):
        body = body.encode("utf-8")
    hdrs = {"__raw_head__": b"HTTP/1.1 %d X\r\n\r\n" % status,
           "__request_line__": "GET / HTTP/1.1",
           "__request_headers__": [("Host", "www.kci.go.kr")],
           "__ip__": "127.0.0.1"}
    if extra_headers:
        hdrs.update(extra_headers)
    return status, body, hdrs


def test_parse_article_page():
    meta = kcicore.parse_article_page(FAKE_ARTICLE_PAGE)
    assert meta["title"] == "Computer Graphics"
    assert meta["authors"] == ["Sung-Eui Yoon", "Seungyong Lee"]
    assert meta["journal"] == "Journal of the Korea Computer Graphics Society"
    assert meta["year"] == "2012"
    assert meta["doi"] == "10.15701/kcgs.2012.18.2.17"
    print("test_core: parse_article_page reads every real citation_* meta "
          "tag, including repeated citation_author tags")


def test_archive_article_fetches_pdf_with_referer():
    """The entire real gate confirmed live: poDownload.kci only serves
    the real PDF when the request's own Referer header is set -- this
    must be exactly the article page's own url, since that is the only
    thing ArchiveBot's own recursive crawl (or anyone else) could ever
    plausibly have as a Referer for this url, and it's confirmed
    sufficient on the real site."""
    calls = {}

    def fake_http_get(url, headers=None, **kw):
        calls[url] = headers
        if "ciSereArtiView" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + (FAKE_ARTICLE_PAGE,)
        if "poDownload" in url:
            assert headers and headers.get("Referer"), \
                "download request must carry a Referer header"
            assert "ciSereArtiView" in headers["Referer"]
            return (_fake_response(
                200, FAKE_PDF_BYTES, {"Content-Type": "application/pdf"})
                + (None,))
        raise AssertionError("unexpected request: %s" % url)

    real = kcicore.http_get
    kcicore.http_get = fake_http_get
    try:
        rec = kcicore.archive_article("ART001664545", warc=None, delay=0,
                                      log=lambda *_: None)
    finally:
        kcicore.http_get = real
    assert rec["status"] == "archived"
    assert rec["file_id"] == "KCI_FI001664545"
    assert rec["pdf_bytes"] == len(FAKE_PDF_BYTES)
    assert rec["meta"]["title"] == "Computer Graphics"
    print("test_core: archive_article fetches the real PDF by setting "
          "Referer to the article page's own url -- the one real gate "
          "confirmed live, no session/cookie needed")


def test_archive_article_no_file_is_metadata_only():
    def fake_http_get(url, headers=None, **kw):
        return _fake_response(200, FAKE_ARTICLE_PAGE_NO_FILE) + \
            (FAKE_ARTICLE_PAGE_NO_FILE,)

    real = kcicore.http_get
    kcicore.http_get = fake_http_get
    try:
        rec = kcicore.archive_article("ART000850834", warc=None,
                                      log=lambda *_: None)
    finally:
        kcicore.http_get = real
    assert rec["status"] == "archived_metadata_only_no_file"
    assert rec["file_id"] is None
    assert rec["meta"]["title"] == "A Theory Paper With No File"
    print("test_core: an article with no fncDown() download control is "
          "recorded as metadata-only, not an error")


def test_archive_article_not_found():
    def fake_http_get(url, headers=None, **kw):
        return _fake_response(200, FAKE_NOT_FOUND_PAGE) + (FAKE_NOT_FOUND_PAGE,)

    real = kcicore.http_get
    kcicore.http_get = fake_http_get
    try:
        rec = kcicore.archive_article("ART999999999", warc=None,
                                      log=lambda *_: None)
    finally:
        kcicore.http_get = real
    assert rec["status"] == "not_found"
    print("test_core: archive_article recognizes the real \"this paper "
          "does not exist\" alert on an HTTP 200 page as not_found -- no "
          "\"always 200\" anti-pattern left unhandled")


def test_archive_article_download_refused_is_metadata_only():
    """A real, confirmed-live outcome distinct from not_found: the article
    page itself is real and has a download control, but the file fetch
    comes back with the site's own "direct viewing isn't possible" refusal
    instead of real PDF bytes -- recorded as metadata-only, never retried
    with a guessed workaround."""
    def fake_http_get(url, headers=None, **kw):
        if "ciSereArtiView" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + (FAKE_ARTICLE_PAGE,)
        return _fake_response(200, FAKE_DOWNLOAD_REFUSED_PAGE) + \
            (FAKE_DOWNLOAD_REFUSED_PAGE,)

    real = kcicore.http_get
    kcicore.http_get = fake_http_get
    try:
        rec = kcicore.archive_article("ART001664545", warc=None,
                                      log=lambda *_: None)
    finally:
        kcicore.http_get = real
    assert rec["status"] == "archived_metadata_only_download_refused"
    assert rec["pdf_bytes"] is None
    print("test_core: a real download refusal is recorded as "
          "metadata-only, distinct from both not_found and a real success")


def test_extract_outlinks_survives_an_unparseable_url_shaped_string():
    """A real, confirmed live crash found on this warrior family's
    newsmth-grab sibling: urlsplit() can raise ValueError ('Invalid IPv6
    URL') on some real URL-shaped text instead of just finding no
    hostname. One bad match must not swallow the good match right after
    it either."""
    outlinks = kcicore.extract_outlinks([
        "bad http://example.com·[FROM: 1.2.3.4] but good "
        "https://real.example/x",
    ])
    assert outlinks == ["https://real.example/x"]
    print("test_core: extract_outlinks skips an unparseable URL-shaped "
          "string instead of crashing, and still finds the good link "
          "after it")


def test_warc_output_shape():
    tmp = tempfile.mkdtemp()
    warc_path = os.path.join(tmp, "test.warc.gz")
    warc = WarcWriter(warc_path, compress="gzip")

    def fake_http_get(url, headers=None, **kw):
        if "ciSereArtiView" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + (FAKE_ARTICLE_PAGE,)
        return (_fake_response(
            200, FAKE_PDF_BYTES, {"Content-Type": "application/pdf"})
            + (None,))

    real = kcicore.http_get
    kcicore.http_get = fake_http_get
    try:
        kcicore.archive_article("ART001664545", out_dir=tmp, warc=warc,
                                delay=0, log=lambda *_: None)
    finally:
        kcicore.http_get = real
        warc.close()

    import re as _re
    records = list(warcutil.read_records(warc_path))
    types_ = [_re.search(r"WARC-Type:\s*(\S+)", r[0]).group(1)
             for r in records]
    assert types_ == ["warcinfo", "response", "request", "response",
                      "request"], types_
    print("test_core: archive_article's real HTTP transactions (article "
          "page, PDF download) are written as proper WARC response/"
          "request pairs")


def main():
    test_parse_article_page()
    test_archive_article_fetches_pdf_with_referer()
    test_archive_article_no_file_is_metadata_only()
    test_archive_article_not_found()
    test_archive_article_download_refused_is_metadata_only()
    test_extract_outlinks_survives_an_unparseable_url_shaped_string()
    test_warc_output_shape()
    print("test_core: all assertions passed")


if __name__ == "__main__":
    main()
