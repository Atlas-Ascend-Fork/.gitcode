"""query-pipeline 纯逻辑测试: 门禁标签判定 / 前置拦截 / sha 守卫 / 工具函数"""
import io
import zipfile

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


# ---- api-check 日志与级别解析 ----
def _api_job(job_id="1", status="COMPLETED", identifier="JOB_api_check", name="api-check"):
    return {"id": job_id, "status": status, "identifier": identifier, "name": name}


def _mock_log_download(monkeypatch, logs, calls=None):
    def fake_download(owner, repo, run_id, job_id, token):
        if calls is not None:
            calls.append((owner, repo, run_id, job_id, token))
        return logs.get(str(job_id))

    monkeypatch.setattr(q, "download_job_log", fake_download)


def test_extract_log_text_plain():
    assert q.extract_log_text(b"line1\nAPI_CHECK_LEVEL=warn") == "line1\nAPI_CHECK_LEVEL=warn"


def test_extract_log_text_empty():
    assert q.extract_log_text(b"") == ""
    assert q.extract_log_text(None) == ""


def test_extract_log_text_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("b.log", "second")
        zf.writestr("a.log", "first")
    assert q.extract_log_text(buf.getvalue()) == "first\nsecond"


def test_extract_log_text_invalid_utf8_is_replaced():
    assert "\uFFFD" in q.extract_log_text(b"\xff")


def test_find_api_check_jobs_variants():
    jobs = [
        _api_job("1", identifier="JOB_api_check_1"),
        _api_job("2", identifier="JOB_api-check-2"),
        _api_job("3", identifier="other", name="API_CHECK"),
        _api_job("4", identifier="other", name="api-check"),
        _api_job("5", identifier="JOB_Compile_0", name="Compile"),
    ]
    assert [job["id"] for job in q.find_api_check_jobs(jobs)] == ["1", "2", "3", "4"]


def test_find_api_check_jobs_no_match():
    assert q.find_api_check_jobs([_api_job("1", identifier="JOB_Compile_0", name="Compile")]) == []


def test_read_api_check_level_no_api_jobs(monkeypatch):
    calls = []
    _mock_log_download(monkeypatch, {}, calls)
    assert q.read_api_check_level("cann", ".gitcode", "run", [
        _api_job("1", identifier="JOB_Compile_0", name="Compile"),
    ], "tok") == ""
    assert calls == []


def test_read_api_check_level_skips_failed_api_job(monkeypatch):
    calls = []
    _mock_log_download(monkeypatch, {"1": b"API_CHECK_LEVEL=warn"}, calls)
    jobs = [
        _api_job("1", status="FAILED"),
        _api_job("2", status="COMPLETED"),
    ]
    assert q.read_api_check_level("cann", ".gitcode", "run", jobs, "tok") == ""
    assert calls == []


def test_read_api_check_level_skips_job_without_id(monkeypatch):
    calls = []
    _mock_log_download(monkeypatch, {"1": b"API_CHECK_LEVEL=warn"}, calls)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job(None)], "tok") == ""
    assert calls == []


def test_read_api_check_level_missing_log(monkeypatch):
    _mock_log_download(monkeypatch, {}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == ""


def test_read_api_check_level_missing_marker(monkeypatch):
    _mock_log_download(monkeypatch, {"1": b"no marker here"}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == ""


def test_read_api_check_level_last_marker_wins(monkeypatch):
    _mock_log_download(monkeypatch, {"1": b"API_CHECK_LEVEL=warn\nAPI_CHECK_LEVEL=info"}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == "info"


def test_read_api_check_level_case_insensitive(monkeypatch):
    _mock_log_download(monkeypatch, {"1": b"api_check_level=WARN"}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == "warn"


def test_read_api_check_level_warn_has_priority(monkeypatch):
    calls = []
    _mock_log_download(monkeypatch, {
        "1": b"API_CHECK_LEVEL=info",
        "2": b"API_CHECK_LEVEL=warn",
    }, calls)
    jobs = [_api_job("1"), _api_job("2")]
    assert q.read_api_check_level("cann", ".gitcode", "run-1", jobs, "tok") == "warn"
    assert calls == [
        ("cann", ".gitcode", "run-1", "1", "tok"),
        ("cann", ".gitcode", "run-1", "2", "tok"),
    ]


def test_read_api_check_level_error_and_warn_returns_warn(monkeypatch):
    _mock_log_download(monkeypatch, {
        "1": b"API_CHECK_LEVEL=error",
        "2": b"API_CHECK_LEVEL=warn",
    }, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1"), _api_job("2")], "tok") == "warn"


def test_read_api_check_level_error(monkeypatch):
    _mock_log_download(monkeypatch, {"1": b"API_CHECK_LEVEL=info\nAPI_CHECK_LEVEL=error"}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == "error"


def test_read_api_check_level_from_zip_log(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("job.log", "API_CHECK_LEVEL=warn\n")
    _mock_log_download(monkeypatch, {"1": buf.getvalue()}, None)
    assert q.read_api_check_level("cann", ".gitcode", "run", [_api_job("1")], "tok") == "warn"


# ---- apply_label_by_jobs: CI 标签与 API 标签 ----
def _mock_apply_label(monkeypatch, api_level, jobs):
    calls = {"batch": [], "remove": [], "add": [], "read": []}

    def fake_read(owner, repo, run_id, run_jobs, token):
        calls["read"].append((owner, repo, run_id, token, len(run_jobs)))
        return api_level

    monkeypatch.setattr(q, "read_api_check_level", fake_read)
    monkeypatch.setattr(q, "remove_pr_labels_batch",
                        lambda *args: calls["batch"].append(args))
    monkeypatch.setattr(q, "remove_pr_label",
                        lambda *args: calls["remove"].append(args))
    monkeypatch.setattr(q, "add_pr_label",
                        lambda *args: calls["add"].append(args))
    q.apply_label_by_jobs("cann", ".gitcode", 297, jobs, "tok", "run-1")
    return calls


def test_apply_label_warn_adds_api_failed(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "warn", [_api_job("1")])
    assert calls["read"] == [("cann", ".gitcode", "run-1", "tok", 1)]
    assert calls["batch"] == [
        ("cann", ".gitcode", 297, [q.LABEL_PASS, q.LABEL_FAIL, q.LABEL_RUNNING], "tok"),
    ]
    assert [call[3] for call in calls["remove"]] == [q.LABEL_API_PASS, q.LABEL_API_FAILED]
    assert [call[3] for call in calls["add"]] == [q.LABEL_PASS, q.LABEL_API_FAILED]


def test_apply_label_info_adds_api_pass(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "info", [_api_job("1")])
    assert [call[3] for call in calls["add"]] == [q.LABEL_PASS, q.LABEL_API_PASS]


def test_apply_label_error_does_not_add_api_label(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "error", [_api_job("1")])
    assert [call[3] for call in calls["add"]] == [q.LABEL_PASS]
    assert [call[3] for call in calls["remove"]] == [q.LABEL_API_PASS, q.LABEL_API_FAILED]


def test_apply_label_no_api_level_does_not_add_api_label(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "", [_api_job("1")])
    assert [call[3] for call in calls["add"]] == [q.LABEL_PASS]


def test_apply_label_ci_failure_and_api_info_are_independent(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "info", [_api_job("1", status="FAILED")])
    assert [call[3] for call in calls["add"]] == [q.LABEL_FAIL, q.LABEL_API_PASS]


def test_apply_label_neutral_jobs_do_not_fail_ci(monkeypatch):
    calls = _mock_apply_label(monkeypatch, "info", [_api_job("1", status="SKIPPED")])
    assert [call[3] for call in calls["add"]] == [q.LABEL_PASS, q.LABEL_API_PASS]


def test_apply_label_without_pr_number_skips(monkeypatch):
    calls = {"batch": [], "remove": [], "add": [], "read": []}
    monkeypatch.setattr(q, "read_api_check_level",
                        lambda *args: calls["read"].append(args) or "")
    monkeypatch.setattr(q, "remove_pr_labels_batch",
                        lambda *args: calls["batch"].append(args))
    monkeypatch.setattr(q, "remove_pr_label",
                        lambda *args: calls["remove"].append(args))
    monkeypatch.setattr(q, "add_pr_label",
                        lambda *args: calls["add"].append(args))
    q.apply_label_by_jobs("cann", ".gitcode", 0, [_api_job("1")], "tok", "run-1")
    assert calls == {"batch": [], "remove": [], "add": [], "read": []}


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
    monkeypatch.setattr(q, "apply_label_by_jobs", lambda o, r, pr, jobs, t, run_id=None: state["labels"].append("write"))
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
