"""ut-cov-report get_classify_rule_content 纯逻辑测试: 分类规则列表格式转换"""
import get_classify_rule_content as m


def test_modify_classify_rule_list_basic():
    assert m.modify_classify_rule_list(["conv", "pool"]) == ["*/conv*", "*/pool*"]


def test_modify_classify_rule_list_empty():
    assert m.modify_classify_rule_list([]) == []


def test_modify_classify_rule_list_single():
    assert m.modify_classify_rule_list(["norm"]) == ["*/norm*"]
