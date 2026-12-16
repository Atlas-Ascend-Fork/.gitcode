"""query-pipeline 纯逻辑测试: 门禁标签判定 / 前置拦截 / sha 守卫 / 工具函数"""
import query_pipeline as q


# ---- is_preblocked_run: issue#534 前置拦截识别 ----
def test_preblocked_only_prebuild_failed():
    """仅 PreBuild_pipeline 失败 -> 前置拦截(权限拒绝/PR冲突)"""
    failed = [{"name": "PreBuild_pipeline", "identifier": "JOB_pre_1"}]
    assert q.is_preblocked_run(failed) is True


def test_preblocked_prebuild_other_identifier():
    """identifier 变体(job_pre_1)也应识别"""
    failed = [{"name": "x", "identifier": "job_pre_1"}]
    assert q.is_preblocked_run(failed) is True


def test_not_preblocked_empty():
    """无失败 Job -> 非前置拦截"""
    assert q.is_preblocked_run([]) is False


def test_not_preblocked_compile_failed():
    """真实编译失败(仅 Compile) -> 非前置拦截, 正常分析"""
    failed = [{"name": "Compile", "identifier": "JOB_Compile_0"}]
    assert q.is_preblocked_run(failed) is False


def test_not_preblocked_mixed_failure():
    """PreBuild + 其他 Job 同时失败 -> 非前置拦截(避免误判)"""
    failed = [
        {"name": "PreBuild_pipeline", "identifier": "JOB_pre_1"},
        {"name": "Compile", "identifier": "JOB_Compile_0"},
    ]
    assert q.is_preblocked_run(failed) is False


def test_not_preblocked_post_build_only():
    """仅 PostBuild 失败 -> 非前置拦截"""
    failed = [{"name": "PostBuild", "identifier": "job_post_0"}]
    assert q.is_preblocked_run(failed) is False


# ---- 时间工具 ----
def test_ts_to_str_zero():
    assert q.ts_to_str(0) == "N/A"


def test_ts_to_str_valid():
    # 2026-01-01 00:00:00 UTC 对应毫秒
    import time
    ms = 1767225600000
    out = q.ts_to_str(ms)
    assert "2026-01-01" in out


def test_ms_to_str_zero():
    assert q.ms_to_str(0) == "-"


def test_ms_to_str_seconds():
    assert q.ms_to_str(30000) == "30.0s"


def test_ms_to_str_minutes():
    assert q.ms_to_str(90000) == "1m30s"


# ---- parse_url ----
def test_parse_url_run():
    owner, repo, rid = q.parse_url("https://gitcode.com/CANN/ops-nn/actions/runs/abc123")
    assert (owner, repo) == ("CANN", "ops-nn")
    assert rid == "abc123"


def test_parse_url_job():
    owner, repo, rid = q.parse_url("https://gitcode.com/CANN/ops-nn/actions/runs/abc123/jobs/456")
    assert (owner, repo) == ("CANN", "ops-nn")
    assert rid == "abc123"


# ---- query_pr_runs: 服务端过滤 + start_time 排序 ----
def test_query_pr_runs_uses_pull_request_filter(monkeypatch):
    """runs 接口应带 pull_request_id 过滤参数"""
    captured = {}
    def fake_request(url, token, method="GET", data=None):
        captured["url"] = url
        return 200, {"workflow_runs": []}
    monkeypatch.setattr(q, "api_request", fake_request)
    q.query_pr_runs("cann", "x", 42, "tok")
    assert "pull_request_id=42" in captured["url"]


def test_query_pr_runs_sorts_by_start_time(monkeypatch):
    """按 start_time 降序——run_number 在编号重置后跨周期不可比, 以触发时间为准"""
    runs = [
        {"workflow_run_id": "A", "pull_request_id": "1", "run_number": 5, "start_time": 100},
        {"workflow_run_id": "B", "pull_request_id": "1", "run_number": 7, "start_time": 50},
        {"workflow_run_id": "C", "pull_request_id": "1", "run_number": 6, "start_time": 90},
        {"workflow_run_id": "OTHER", "pull_request_id": "2", "run_number": 99, "start_time": 999},
    ]
    monkeypatch.setattr(q, "api_request", lambda u, t, method="GET", data=None: (200, {"workflow_runs": runs}))
    out = q.query_pr_runs("cann", "x", "1", "tok")
    nums = [r["run_number"] for r in out]
    assert nums == [5, 6, 7], f"应按 start_time 降序(5@100, 6@90, 7@50), 实际 {nums}"
    assert all(r["run_id"] != "OTHER" for r in out), "非该 PR 的 run 应被过滤"


def test_query_pr_runs_sorts_by_start_time_after_renumber(monkeypatch):
    """run_number 编号重置后(asc-devkit #11021→#22), start_time 排序仍正确"""
    runs = [
        {"workflow_run_id": "NEW", "pull_request_id": "1", "run_number": 22, "start_time": 2000},
        {"workflow_run_id": "OLD", "pull_request_id": "1", "run_number": 11012, "start_time": 1000},
    ]
    monkeypatch.setattr(q, "api_request", lambda u, t, method="GET", data=None: (200, {"workflow_runs": runs}))
    out = q.query_pr_runs("cann", "x", "1", "tok")
    assert [r["run_id"] for r in out] == ["NEW", "OLD"], \
        "编号重置后新 run(#22)应按 start_time 排在前, 而非 run_number(11012)"


def test_query_pr_runs_empty(monkeypatch):
    monkeypatch.setattr(q, "api_request", lambda u, t, method="GET", data=None: (200, {"workflow_runs": []}))
    assert q.query_pr_runs("cann", "x", 1, "tok") == []


def test_query_pr_runs_api_fail(monkeypatch):
    monkeypatch.setattr(q, "api_request", lambda u, t, method="GET", data=None: (500, "err"))
    assert q.query_pr_runs("cann", "x", 1, "tok") == []


# ---- is_latest_run ----
def test_is_latest_run_true(monkeypatch):
    """本 run 是列表首位(start_time 最新, 由 query_pr_runs 排序) -> 是最新"""
    runs = [{"run_id": "A", "run_number": 9}, {"run_id": "B", "run_number": 8}]
    monkeypatch.setattr(q, "query_pr_runs", lambda o, r, pr, t: runs)
    ok, latest = q.is_latest_run("cann", "x", 1, "A", "tok")
    assert ok is True
    assert latest["run_id"] == "A"


def test_is_latest_run_false(monkeypatch):
    """本 run 非列表首位(更晚 run 已触发) -> 不是最新"""
    runs = [{"run_id": "A", "run_number": 9}, {"run_id": "B", "run_number": 8}]
    monkeypatch.setattr(q, "query_pr_runs", lambda o, r, pr, t: runs)
    ok, latest = q.is_latest_run("cann", "x", 1, "B", "tok")
    assert ok is False
    assert latest["run_id"] == "A"


def test_is_latest_run_empty_list(monkeypatch):
    """查不到 runs -> 放行(返回 True, None)"""
    monkeypatch.setattr(q, "query_pr_runs", lambda o, r, pr, t: [])
    ok, latest = q.is_latest_run("cann", "x", 1, "A", "tok")
    assert ok is True
    assert latest is None


# ---- apply_label_with_guard ----
def _setup_guard_mocks(monkeypatch, pr_head="same_head_abc", runs=None):
    """mock API 相关, 返回各类 spy"""
    state = {"labels": [], "removed": [], "warnings": []}
    monkeypatch.setattr(q, "query_pr_detail", lambda o, r, pr, t: {"head": {"sha": pr_head}})
    monkeypatch.setattr(q, "is_latest_run", lambda o, r, pr, run_id, t: (True, {"run_id": run_id, "run_number": 1, "status": "COMPLETED"}))
    monkeypatch.setattr(q, "apply_label_by_jobs", lambda o, r, pr, jobs, t: state["labels"].append("write"))
    monkeypatch.setattr(q, "remove_pr_label", lambda o, r, pr, lbl, t: state["removed"].append(lbl))
    monkeypatch.setattr(q, "LABEL_RUNNING", "ci-pipeline-running")
    return state


def test_guard_sha_match_writes_label(monkeypatch):
    """触发 head == PR 当前 head -> 正常写标签"""
    state = _setup_guard_mocks(monkeypatch, pr_head="abc123", )
    q.apply_label_with_guard("cann", "x", 1, "run1", {}, [], "tok", trigger_head_sha="abc123")
    assert state["labels"] == ["write"]
    assert state["removed"] == []


def test_guard_sha_mismatch_skip_and_clear_running(monkeypatch):
    """触发 head != PR 当前 head(触发后推新提交) -> 不写标签, 清 running"""
    state = _setup_guard_mocks(monkeypatch, pr_head="new_head_xyz")
    q.apply_label_with_guard("cann", "x", 1, "run1", {}, [], "tok", trigger_head_sha="old_head_abc")
    assert state["labels"] == []
    assert "ci-pipeline-running" in state["removed"]


def test_guard_sha_absent_continues(monkeypatch):
    """trigger_head_sha 为空 -> 跳过 sha 比对, 继续最新 run 校验"""
    state = _setup_guard_mocks(monkeypatch)
    q.apply_label_with_guard("cann", "x", 1, "run1", {}, [], "tok", trigger_head_sha=None)
    assert state["labels"] == ["write"]


def test_guard_not_latest_skip_and_clear_running(monkeypatch):
    """非最新 run -> 不写标签, 清 running"""
    state = _setup_guard_mocks(monkeypatch, pr_head="abc123")
    monkeypatch.setattr(q, "is_latest_run",
                        lambda o, r, pr, run_id, t: (False, {"run_id": "newer", "run_number": 2, "status": "COMPLETED"}))
    q.apply_label_with_guard("cann", "x", 1, "run1", {}, [], "tok", trigger_head_sha="abc123")
    assert state["labels"] == []
    assert "ci-pipeline-running" in state["removed"]


def test_guard_both_pass_writes_label(monkeypatch):
    """sha 一致 + 最新 run -> 写标签"""
    state = _setup_guard_mocks(monkeypatch, pr_head="abc123")
    monkeypatch.setattr(q, "is_latest_run",
                        lambda o, r, pr, run_id, t: (True, {"run_id": "run1", "run_number": 1, "status": "COMPLETED"}))
    q.apply_label_with_guard("cann", "x", 1, "run1", {}, [], "tok", trigger_head_sha="abc123")
    assert state["labels"] == ["write"]
    assert state["removed"] == []
