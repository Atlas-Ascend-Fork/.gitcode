"""api-check 纯逻辑测试: 校验级别 / 步骤输出 / 确定性违例拦截"""
import contextlib
import io
import json
import os
import re
from pathlib import Path

import pytest

SHELL = Path(__file__).resolve().parents[3] / "actions" / "api-check" / "dist" / "api_check.sh"
OUTPUT_PATH = "/tmp/api-check-test-output"


def _load_embedded_script():
    text = SHELL.read_text(encoding="utf-8")
    match = re.search(r"cat <<'EOF' > /tmp/get_result.py\n(.*?)\nEOF\n", text, re.S)
    assert match, "api_check.sh 中未找到结果解析脚本"
    return match.group(1)


EMBEDDED_SCRIPT = _load_embedded_script()


class _UnclosedStringIO(io.StringIO):
    """with 语句退出时保留内容，便于测试读取写出的步骤输出。"""

    def close(self):
        pass


def _run(data, enable_output=True):
    """执行 api_check.sh 内嵌的结果解析脚本，返回 (exit_code, stdout, outputs)。"""
    files = {}

    def fake_open(path, mode="r", *args, **kwargs):
        if path == "/tmp/api_check_output.txt":
            return _UnclosedStringIO(json.dumps({"data": data}, ensure_ascii=False))
        if mode.startswith("a"):
            files.setdefault(path, _UnclosedStringIO())
            return files[path]
        return _UnclosedStringIO()

    env = {
        "ATOMGIT_OUTPUT": OUTPUT_PATH if enable_output else "",
        "ATOMGIT_STEP_SUMMARY": "",
    }
    old_env = {key: os.environ.get(key) for key in env}
    stdout = io.StringIO()
    try:
        os.environ.update(env)
        with contextlib.redirect_stdout(stdout):
            with pytest.raises(SystemExit) as exc:
                exec(compile(EMBEDDED_SCRIPT, str(SHELL), "exec"), {"open": fake_open})
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    outputs = {}
    output_text = files.get(OUTPUT_PATH, io.StringIO()).getvalue()
    for line in output_text.splitlines():
        key, value = line.split("=", 1)
        outputs[key] = value
    return exc.value.code, stdout.getvalue(), outputs


def test_no_data_defaults_to_info_and_pass():
    code, stdout, outputs = _run(None)
    assert code == 0
    assert "API_CHECK_LEVEL=info" in stdout
    assert outputs == {"level": "info", "data_level": "", "status": "pass"}


def test_warn_level_passes():
    code, stdout, outputs = _run({"level": "warn", "messages": []})
    assert code == 0
    assert "API_CHECK_LEVEL=warn" in stdout
    assert outputs == {"level": "warn", "data_level": "warn", "status": "pass"}


def test_info_level_passes():
    code, _, outputs = _run({"level": "info", "messages": []})
    assert code == 0
    assert outputs == {"level": "info", "data_level": "info", "status": "pass"}


def test_error_level_fails():
    code, stdout, outputs = _run({"level": "error", "messages": []})
    assert code == 1
    assert "API_CHECK_LEVEL=error" in stdout
    assert outputs == {"level": "error", "data_level": "error", "status": "fail"}


def test_level_is_normalized_to_lowercase():
    code, _, outputs = _run({"level": " WARN ", "messages": []})
    assert code == 0
    assert outputs["level"] == "warn"
    assert outputs["data_level"] == "warn"


def test_unknown_level_treated_as_info():
    code, _, outputs = _run({"level": "unknown", "messages": []})
    assert code == 0
    assert outputs["level"] == "info"
    assert outputs["data_level"] == "unknown"


def test_block_category_forces_error_even_if_server_warn():
    data = {
        "level": "warn",
        "messages": ["***包内重复头文件***", "-- include/a.h"],
    }
    code, stdout, outputs = _run(data)
    assert code == 1
    assert "API_CHECK_LEVEL=error" in stdout
    assert outputs == {"level": "error", "data_level": "warn", "status": "fail"}


def test_no_output_file_when_env_missing():
    code, _, outputs = _run({"level": "info"}, enable_output=False)
    assert code == 0
    assert outputs == {}
