"""staticcheck sc_public_module 纯逻辑测试: diff 新增行解析 / 行号范围转换"""
import sc_public_module as m

DIFF = """@@ -10,3 +10,4 @@
 context
+added line 1
+added line 2
 context2
"""


def test_any_diff_info_added_lines():
    lines = m.any_diff_info(DIFF)
    assert lines == [11, 12]


def test_any_diff_info_empty():
    assert m.any_diff_info("") == []


def test_any_diff_info_no_added():
    diff = "@@ -1,2 +1,2 @@\n context\n context2\n"
    assert m.any_diff_info(diff) == []


def test_convert_to_ranges_contiguous():
    r = m.convert_to_ranges([1, 2, 3])
    assert r == [{1, 3}]


def test_convert_to_ranges_gap():
    r = m.convert_to_ranges([1, 2, 5])
    assert {1, 2} in r
    assert {5, 5} in r


def test_convert_to_ranges_empty():
    assert m.convert_to_ranges([]) == []


def test_is_number_in_ranges_true():
    assert m.is_number_in_ranges(2, [{1, 3}]) is True


def test_is_number_in_ranges_false():
    assert m.is_number_in_ranges(5, [{1, 3}]) is False
