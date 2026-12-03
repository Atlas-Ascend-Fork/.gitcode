"""pre-pipeline 纯逻辑测试: 触发者黑名单 / 权限校验"""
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
