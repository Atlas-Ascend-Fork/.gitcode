"""check-simt-cpp-api 纯逻辑测试: 源文件判定 / 新增行解析 / 注释字符串遮蔽 / SIMT API 匹配"""
import check_simt_cpp_api as m


# ---- is_source_file: 源文件后缀判定 ----
def test_source_cpp():
    assert m.is_source_file("a/b.cpp") is True


def test_source_headers():
    assert m.is_source_file("x.h") is True
    assert m.is_source_file("x.hpp") is True
    assert m.is_source_file("x.cc") is True
    assert m.is_source_file("x.inc") is True


def test_source_uppercase_suffix():
    assert m.is_source_file("x.CPP") is True


def test_not_source_python():
    assert m.is_source_file("a.py") is False


def test_not_source_markdown():
    assert m.is_source_file("README.md") is False


# ---- mask_non_code: 注释/字符串遮蔽 ----
def test_mask_line_comment():
    """// 注释被空格替换, 注释内的 Simt:: 不残留"""
    out = m.mask_non_code("code(); // Simt::Foo")
    assert "Simt::Foo" not in out


def test_mask_block_comment():
    out = m.mask_non_code("a; /* Simt::Bar */ b;")
    assert "Simt::Bar" not in out


def test_mask_string_literal():
    """字符串字面量内容被遮蔽"""
    out = m.mask_non_code('log("Simt::Baz");')
    assert "Simt::Baz" not in out


def test_mask_keeps_real_code():
    """真实代码中的 Simt:: 保留"""
    out = m.mask_non_code("Simt::RealApi(x);")
    assert "Simt::RealApi" in out


def test_mask_length_preserved():
    """遮蔽前后长度一致(保持位置对齐)"""
    src = "a; /* xx */ b; // yy"
    assert len(m.mask_non_code(src)) == len(src)


# ---- parse_added_lines: diff 新增行解析 ----
DIFF = """diff --git a/foo.cc b/foo.cc
--- a/foo.cc
+++ b/foo.cc
@@ -1,2 +1,3 @@
 context
+Simt::Blocked(x);
+Simt::UintDiv(y);
 context2
"""


def test_parse_added_lines_basic():
    added = m.parse_added_lines(DIFF)
    assert "foo.cc" in added
    contents = [c for _, c in added["foo.cc"]]
    assert "Simt::Blocked(x);" in contents
    assert "Simt::UintDiv(y);" in contents


def test_parse_added_lines_line_numbers():
    added = m.parse_added_lines(DIFF)
    # 第一行新增在第 2 行(上下文占第1行)
    nums = [n for n, _ in added["foo.cc"]]
    assert nums == [2, 3]


def test_parse_added_lines_non_source_ignored():
    """非源文件(.md)的新增行不收集"""
    md_diff = """+++ b/README.md
@@ -1,0 +1,1 @@
+Simt::Foo
"""
    added = m.parse_added_lines(md_diff)
    assert "README.md" not in added


# ---- SIMT_CPP_API_PATTERN: 匹配 ----
def test_pattern_match_plain():
    mm = m.SIMT_CPP_API_PATTERN.search("Simt::Foo(x)")
    assert mm and mm.group(1) == "Foo"


def test_pattern_match_ascendc_prefix():
    mm = m.SIMT_CPP_API_PATTERN.search("AscendC::Simt::Bar(x)")
    assert mm and mm.group(1) == "Bar"


def test_pattern_match_whitelist_uintdiv():
    mm = m.SIMT_CPP_API_PATTERN.search("Simt::UintDiv(x)")
    assert mm and mm.group(1) in m.SIMT_CPP_API_WHITELIST


# ---- USING_SIMT_NAMESPACE_PATTERN ----
def test_using_namespace_simt():
    assert m.USING_SIMT_NAMESPACE_PATTERN.search("using namespace Simt;") is not None


def test_using_namespace_ascendc_simt():
    assert m.USING_SIMT_NAMESPACE_PATTERN.search("using namespace AscendC::Simt;") is not None


def test_using_namespace_other_not_match():
    assert m.USING_SIMT_NAMESPACE_PATTERN.search("using namespace std;") is None
