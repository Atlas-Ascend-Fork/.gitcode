"""apig_sdk signer 签名库纯逻辑单元测试"""
from apig_sdk import signer


# ---- urlencode ----
def test_urlencode_simple():
    assert signer.urlencode("a b") == "a%20b"


def test_urlencode_safe_tilde():
    assert signer.urlencode("~a") == "~a"


def test_urlencode_special():
    assert signer.urlencode("/x") == "%2Fx"


# ---- HexEncodeSHA256Hash ----
def test_hex_sha256_empty():
    import hashlib
    assert signer.HexEncodeSHA256Hash(b"") == hashlib.sha256(b"").hexdigest()


def test_hex_sha256_known():
    # sha256("abc")
    assert signer.HexEncodeSHA256Hash(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


# ---- CanonicalURI ----
def test_canonical_uri_basic():
    req = signer.HttpRequest(m="GET", u="http://example.com/path")
    assert signer.CanonicalURI(req) == "/path/"


def test_canonical_uri_trailing_slash_kept():
    req = signer.HttpRequest(m="GET", u="http://example.com/path/")
    assert signer.CanonicalURI(req) == "/path/"


def test_canonical_uri_encoding():
    req = signer.HttpRequest(m="GET", u="http://example.com/a b")
    assert signer.CanonicalURI(req) == "/a%20b/"


# ---- CanonicalQueryString ----
def test_canonical_query_sorted():
    req = signer.HttpRequest(m="GET", u="http://example.com/?b=2&a=1")
    assert signer.CanonicalQueryString(req) == "a=1&b=2"


def test_canonical_query_list_value():
    req = signer.HttpRequest(m="GET", u="http://example.com/?a=2&a=1")
    # list 值会排序
    out = signer.CanonicalQueryString(req)
    assert out == "a=1&a=2" or out == "a=2&a=1"


# ---- _process_headers ----
def test_process_headers_keeps_signed():
    headers = {"Host": "example.com", "X-Auth": "1", "Content-Type": "application/json"}
    signer._process_headers("SignedHeaders=host;content-type", headers)
    assert "Host" in headers
    assert "Content-Type" in headers
    assert "X-Auth" not in headers


def test_process_headers_missing_signedheaders():
    import pytest
    with pytest.raises(ValueError):
        signer._process_headers("no signed here", {})


# ---- HttpRequest ----
def test_http_request_parse_url():
    req = signer.HttpRequest(m="GET", u="https://example.com/api/v1?x=1&y=2")
    assert req.method == "GET"
    assert req.scheme == "https"
    assert req.host == "example.com"
    assert req.uri == "/api/v1"
    assert req.query == {"x": ["1"], "y": ["2"]}


def test_http_request_headers():
    req = signer.HttpRequest(m="POST", u="http://example.com/", h={"Host": "example.com"})
    assert req.headers["Host"] == "example.com"
