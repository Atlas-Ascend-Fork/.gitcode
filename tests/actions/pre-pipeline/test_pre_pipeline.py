"""pre-pipeline 纯逻辑测试: 触发者黑名单 / 权限校验 / API 标签清理"""
import sys

import pre_pipeline as p


# ---- is_blocklisted: 黑名单(逗号分隔, 大小写不敏感) ----
def test_blocklist_hit():
    assert p.is_blocklisted("alice", "bob,alice,carol") is True


def test_blocklist_hit_case_insensitive():
    assert p.is_blocklisted("Alice", "bob,ALICE,carol") is True


def test_blocklist_miss():
    assert p.is_blocklisted("dave", "bob,alice") is False


def test_blocklist_empty_list():
    assert p.is_blocklisted("alice", "") is False


def test_blocklist_empty_actor():
    assert p.is_blocklisted("", "alice") is False


def test_blocklist_ignore_empty_items():
    """逗号分隔中的空项被忽略, 目标仍在列表中则命中"""
    assert p.is_blocklisted("alice", "alice,,carol,") is True


def test_blocklist_whitespace_trim():
    assert p.is_blocklisted(" bob ", "alice,  bob ,carol") is True


# ---- check_push_permission: 权限放通/拦截 ----
def test_permission_author_pass():
    """PR 作者本人放行"""
    ok, reason = p.check_push_permission("cann", "x", "alice", "alice", "tok")
    assert ok is True


def test_permission_empty_actor_pass():
    """无 actor(系统触发)放行"""
    ok, _ = p.check_push_permission("cann", "x", "", "alice", "tok")
    assert ok is True


def test_permission_push_pass(monkeypatch):
    """push 权限放行"""
    monkeypatch.setattr(p, "get_user_permission", lambda o, r, u, t: (True, "push", "成员"))
    ok, _ = p.check_push_permission("cann", "x", "bob", "alice", "tok")
    assert ok is True


def test_permission_admin_pass(monkeypatch):
    """admin 权限放行"""
    monkeypatch.setattr(p, "get_user_permission", lambda o, r, u, t: (True, "admin", "管理员"))
    ok, _ = p.check_push_permission("cann", "x", "bob", "alice", "tok")
    assert ok is True


def test_permission_trusted_role_pass(monkeypatch):
    """维护者类角色(生态维护者/社区维护者)放通"""
    monkeypatch.setattr(p, "get_user_permission", lambda o, r, u, t: (True, "read", "生态维护者"))
    ok, _ = p.check_push_permission("cann", "x", "bob", "alice", "tok")
    assert ok is True


def test_permission_read_block(monkeypatch):
    """read 权限(非可信角色)拦截"""
    monkeypatch.setattr(p, "get_user_permission", lambda o, r, u, t: (True, "read", "生态开发者"))
    ok, reason = p.check_push_permission("cann", "x", "bob", "alice", "tok")
    assert ok is False
    assert "read" in reason


def test_permission_non_member_block(monkeypatch):
    """非仓库成员拦截"""
    monkeypatch.setattr(p, "get_user_permission", lambda o, r, u, t: (False, None, None))
    ok, reason = p.check_push_permission("cann", "x", "bob", "alice", "tok")
    assert ok is False
    assert "非仓库成员" in reason


# ---- main: API 标签清理 ----
def _mock_main(monkeypatch, apply_label="true"):
    calls = {"batch": [], "remove": [], "add": []}
    monkeypatch.setattr(p, "is_blocklisted", lambda actor, blocklist: False)
    monkeypatch.setattr(p, "check_push_permission", lambda *args: (True, ""))
    monkeypatch.setattr(p, "check_pr_conflict", lambda *args: (True, ""))
    monkeypatch.setattr(p, "post_pr_comment", lambda *args, **kwargs: True)
    monkeypatch.setattr(p, "remove_pr_labels_batch",
                        lambda *args: calls["batch"].append(args))
    monkeypatch.setattr(p, "remove_pr_label",
                        lambda *args: calls["remove"].append(args))
    monkeypatch.setattr(p, "add_pr_label",
                        lambda *args: calls["add"].append(args))
    monkeypatch.setattr(sys, "argv", [
        "pre_pipeline.py",
        "--owner", "cann",
        "--repo", ".gitcode",
        "--pr_number", "297",
        "--token", "tok",
        "--apply_label", apply_label,
        "--actor", "alice",
        "--pr_author", "alice",
    ])
    p.main()
    return calls


def test_main_removes_api_labels_individually(monkeypatch):
    calls = _mock_main(monkeypatch)
    assert calls["batch"] == [
        ("cann", ".gitcode", 297, [p.LABEL_PASS, p.LABEL_FAIL], "tok"),
    ]
    assert [call[3] for call in calls["remove"]] == [p.LABEL_API_PASS, p.LABEL_API_FAILED]
    assert [call[3] for call in calls["add"]] == [p.LABEL_RUNNING]


def test_main_does_not_batch_remove_api_labels(monkeypatch):
    calls = _mock_main(monkeypatch)
    assert p.LABEL_API_PASS not in calls["batch"][0][3]
    assert p.LABEL_API_FAILED not in calls["batch"][0][3]


def test_remove_api_label_absent_is_ok(monkeypatch):
    monkeypatch.setattr(p, "api_request", lambda *args, **kwargs: (404, "not found"))
    assert p.remove_pr_label("cann", ".gitcode", 297, p.LABEL_API_PASS, "tok") is True


def test_main_apply_label_false_skips_label_ops(monkeypatch):
    calls = _mock_main(monkeypatch, apply_label="false")
    assert calls == {"batch": [], "remove": [], "add": []}
