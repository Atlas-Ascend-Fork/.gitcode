"""check-oss-dep 纯逻辑测试: 三方依赖版本比对 / 豁免路径"""
import check_oss_dep as m


# ---- _ver_tuple: 版本 -> 元组 ----
def test_ver_tuple_simple():
    assert m._ver_tuple("1.2.3") == (1, 2, 3, 0, 0)


def test_ver_tuple_short():
    assert m._ver_tuple("2.0") == (2, 0, 0, 0, 0)


def test_ver_tuple_padding():
    assert m._ver_tuple("1") == (1, 0, 0, 0, 0)


def test_ver_tuple_non_numeric_tail():
    assert m._ver_tuple("1.2.3rc1") == (1, 2, 3, 0, 0)


# ---- py_ver_key: Python 版本比较 ----
def test_py_ver_ordering():
    """1.2.3 < 1.2.10 < 1.3.0"""
    a, b, c = m.py_ver_key("1.2.3"), m.py_ver_key("1.2.10"), m.py_ver_key("1.3.0")
    assert a < b < c


def test_py_ver_post_greater_than_release():
    """1.2.3.post1 > 1.2.3"""
    post, rel = m.py_ver_key("1.2.3.post1"), m.py_ver_key("1.2.3")
    assert post > rel


def test_py_ver_empty():
    assert m.py_ver_key("") == m.py_ver_key("0")


def test_py_ver_local_suffix_ignored():
    """1.2.3+local 与 1.2.3 相等"""
    assert m.py_ver_key("1.2.3+abc") == m.py_ver_key("1.2.3")


# ---- js_ver_key: NodeJS 版本比较 ----
def test_js_ver_ordering():
    assert m.js_ver_key("1.2.3") < m.js_ver_key("1.2.4")


def test_js_ver_v_prefix():
    assert m.js_ver_key("v1.2.3") == m.js_ver_key("1.2.3")


def test_js_ver_local_suffix_ignored():
    assert m.js_ver_key("1.2.3+build") == m.js_ver_key("1.2.3")


# ---- is_exempt_path: 豁免路径 ----
def test_exempt_markdown():
    assert m.is_exempt_path("docs/guide.md") is True


def test_exempt_pycache():
    assert m.is_exempt_path("src/__pycache__/x.py") is True


def test_exempt_node_modules():
    assert m.is_exempt_path("a/node_modules/b") is True


def test_exempt_git_dir():
    assert m.is_exempt_path("x/.git/config") is True


def test_not_exempt_python_source():
    assert m.is_exempt_path("src/main.py") is False
