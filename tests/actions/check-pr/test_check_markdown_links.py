"""check_markdown_links 纯逻辑测试: Markdown 链接提取 / 锚点生成 / URL 分类 / 邮箱与锚点校验"""
from pathlib import Path

import check_markdown_links as m


# ---- extract_links_from_md ----
def test_extract_inline_link():
    links = m.extract_links_from_md(Path("x.md"), "[text](https://a.com)")
    assert ("https://a.com", "link") in links


def test_extract_image():
    links = m.extract_links_from_md(Path("x.md"), "![alt](img.png)")
    assert ("img.png", "image") in links


def test_extract_autolink():
    links = m.extract_links_from_md(Path("x.md"), "<https://auto.com>")
    assert ("https://auto.com", "link") in links


def test_extract_email_autolink():
    links = m.extract_links_from_md(Path("x.md"), "<a@b.com>")
    assert ("mailto:a@b.com", "email") in links


def test_extract_no_links():
    assert m.extract_links_from_md(Path("x.md"), "plain text no links") == []


# ---- generate_anchor_id ----
def test_anchor_id_lowercase():
    assert m.generate_anchor_id("Hello World") == "hello-world"


def test_anchor_id_strip_punct():
    assert m.generate_anchor_id("Foo, Bar!") == "foo-bar"


def test_anchor_id_multiple_spaces():
    assert m.generate_anchor_id("A   B") == "a-b"


# ---- extract_headers_from_md ----
def test_headers_atx():
    headers = m.extract_headers_from_md("# Title\n## Sub Title")
    assert "title" in headers
    assert "sub-title" in headers


def test_headers_setext():
    headers = m.extract_headers_from_md("Big Header\n==========")
    assert "big-header" in headers


def test_headers_empty():
    assert m.extract_headers_from_md("no headers here") == set()


# ---- classify_link ----
def test_classify_mailto():
    assert m.classify_link("mailto:a@b.com") == ("email", "a@b.com")


def test_classify_tel():
    assert m.classify_link("tel:123") == ("skip", "tel")


def test_classify_anchor():
    assert m.classify_link("#foo") == ("anchor", "foo")


def test_classify_http():
    assert m.classify_link("https://x.com") == ("http", "https://x.com")


def test_classify_relative():
    assert m.classify_link("docs/guide.md") == ("relative", "docs/guide.md")


def test_classify_unsupported_scheme():
    t, v = m.classify_link("ftp://x")
    assert t == "skip"
    assert "unsupported" in v


# ---- check_email ----
def test_email_ok():
    assert m.check_email("user@example.com") == ("OK", None)


def test_email_invalid():
    assert m.check_email("not-an-email") == ("FAILED", "Invalid email format")


# ---- check_anchor ----
def test_anchor_ok():
    assert m.check_anchor("foo", {"foo", "bar"}) == ("OK", None)


def test_anchor_missing():
    r, msg = m.check_anchor("zzz", {"foo"})
    assert r == "FAILED"
    assert "Anchor not found" in msg
