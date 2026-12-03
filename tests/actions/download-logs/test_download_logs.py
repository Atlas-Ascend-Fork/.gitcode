"""download_logs 纯逻辑测试: 日志解压 / 头部生成 / 文件名清理 / 时间与URL解析"""
import io
import zipfile

import download_logs as m


def test_sanitize_filename_windows_chars():
    assert m.sanitize_filename('a<b>:"c/\\|?*') == "a_b___c_____"


def test_sanitize_filename_normal():
    assert m.sanitize_filename("normal_name.log") == "normal_name.log"


def test_ms_to_str_zero():
    assert m.ms_to_str(0) == "-"


def test_ms_to_str_seconds():
    assert m.ms_to_str(1500) == "1.5s"


def test_ms_to_str_minutes():
    assert m.ms_to_str(90000) == "1m30s"


def test_ts_to_str_zero():
    assert m.ts_to_str(0) == "N/A"


def test_parse_url_run():
    owner, repo, rid = m.parse_url("https://gitcode.com/CANN/ops-nn/actions/runs/abc")
    assert (owner, repo) == ("CANN", "ops-nn")
    assert rid == "abc"


def test_extract_zip_content():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("step1.log", "hello log")
        zf.writestr("step2.log", "world")
    buf.seek(0)
    text, src = m.extract_log_from_zip(buf.read(), "JOB_x")
    assert "hello log" in text
    assert "world" in text
    assert src in ("step1.log", "step2.log")


def test_extract_zip_empty_bytes():
    assert m.extract_log_from_zip(b"", "JOB_x") == (None, None)


def test_extract_plain_text():
    text, src = m.extract_log_from_zip(b"plain log line", "JOB_x")
    assert text == "plain log line"
    assert src == "JOB_x.log"


def test_build_header_basic():
    job = {"name": "UT", "identifier": "JOB_ut", "status": "COMPLETED",
           "execute_cost_time": 5000, "start_time": 0, "end_time": 0}
    h = m.build_log_header(job, {"workflow_name": "PR-pipeline", "head_branch": "dev", "pull_request_id": "1"})
    assert "Job: UT" in h
    assert "Identifier: JOB_ut" in h
    assert "Status: COMPLETED" in h
    assert "Workflow: PR-pipeline" in h
    assert "PR: #1" in h


def test_build_header_with_steps():
    job = {"name": "UT", "steps": [{"name": "build", "status": "COMPLETED",
                                    "start_time": 1000, "end_time": 3000}]}
    h = m.build_log_header(job, None)
    assert "build" in h
