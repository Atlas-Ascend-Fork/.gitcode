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
