"""check_md_files 纯逻辑测试: 英文文档判定 / 分支配置选择 / 中英双语配对"""
import check_md_files as m


# ---- is_english_md ----
def test_en_dir():
    assert m.is_english_md("docs/en/guide.md") is True


def test_en_suffix():
    assert m.is_english_md("docs/guide_en.md") is True


def test_chinese_md():
    assert m.is_english_md("docs/guide.md") is False


def test_en_in_filename_not_dir():
    # "en" 只在文件名里不算
    assert m.is_english_md("en.md") is False


# ---- _pick_branch ----
def test_pick_branch_explicit():
    cfg = {"master": ["a"], "dev": ["b"]}
    assert m._pick_branch(cfg, "dev") == ["b"]


def test_pick_branch_fallback_master():
    cfg = {"master": ["a"], "dev": ["b"]}
    assert m._pick_branch(cfg, "feature/x") == ["a"]


def test_pick_branch_fallback_star():
    cfg = {"*": ["z"]}
    assert m._pick_branch(cfg, "feature/x") == ["z"]


def test_pick_branch_list_old_format():
    cfg = ["a", "b"]
    assert m._pick_branch(cfg, "master") == ["a", "b"]


def test_pick_branch_empty():
    assert m._pick_branch({}, "master") == []
