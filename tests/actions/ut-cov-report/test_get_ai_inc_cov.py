"""ut-cov-report get_ai_inc_cov 测试: info 分批合并不丢文件 + diff 状态码区分 + 测试与示例源文件不进入增量覆盖率 + 缺文件退出码跟随拦截标记"""
import os

import pytest

import get_ai_inc_cov as m


def _make_info_files(info_dir, count):
    paths = []
    for i in range(count):
        p = os.path.join(info_dir, "part-%03d.info" % i)
        with open(p, "w", encoding="utf-8") as f:
            f.write("TN:\nSF:ops/foo_%03d.cpp\nDA:1,1\n" % i)
        paths.append(p)
    return paths


@pytest.fixture
def captured_commands(monkeypatch):
    commands = []

    def fake_execute(cmd, *args, **kwargs):
        commands.append(cmd)
        return True, [""]

    monkeypatch.setattr(m.change_xml, "execute", fake_execute)
    return commands


def _input_files_from_commands(commands):
    inputs = []
    for cmd in commands:
        toks = cmd.split()
        for idx, tok in enumerate(toks):
            if tok == "-a" and idx + 1 < len(toks):
                inputs.append(toks[idx + 1])
    return inputs


def test_merge_info_batch_boundary_file_not_lost(tmp_path, captured_commands):
    """101 个非空 info 分 2 批(100+1), 批次边界(下标 99)不得被跳过"""
    info_dir = tmp_path / "infos"
    info_dir.mkdir()
    created = _make_info_files(str(info_dir), 101)

    m.merge_info(str(info_dir), str(tmp_path / "coverage.info"))

    part_inputs = [f for f in _input_files_from_commands(captured_commands)
                   if os.path.basename(f).startswith("part-")]
    assert len(part_inputs) == 101
    assert set(part_inputs) == set(created)


def test_merge_info_exact_batch_size(tmp_path, captured_commands):
    """恰好 100 个 info: 全部进入单批合并命令, 不丢末位(下标 99)"""
    info_dir = tmp_path / "infos"
    info_dir.mkdir()
    created = _make_info_files(str(info_dir), 100)

    m.merge_info(str(info_dir), str(tmp_path / "coverage.info"))

    part_inputs = [f for f in _input_files_from_commands(captured_commands)
                   if os.path.basename(f).startswith("part-")]
    assert len(part_inputs) == 100
    assert set(part_inputs) == set(created)
    # 恰好一批: 只产生一个 temp 分批输出
    temp_cmds = [c for c in captured_commands
                 if " -o " in c and "/temp" in c.split(" -o ")[-1]]
    assert len(temp_cmds) == 1


def test_merge_info_no_nonempty_info_exits(tmp_path, captured_commands):
    """无非空 info 文件: 提前退出(不产生任何合并命令)"""
    info_dir = tmp_path / "infos"
    info_dir.mkdir()

    with pytest.raises(SystemExit) as ei:
        m.merge_info(str(info_dir), str(tmp_path / "coverage.info"))

    assert ei.value.code == 0
    assert captured_commands == []


def test_merge_info_multi_batch_all_covered(tmp_path, captured_commands):
    """250 个 info 分 3 批(100+100+50), 全部恰好进入一个合并命令"""
    info_dir = tmp_path / "infos"
    info_dir.mkdir()
    created = _make_info_files(str(info_dir), 250)

    m.merge_info(str(info_dir), str(tmp_path / "coverage.info"))

    part_inputs = [f for f in _input_files_from_commands(captured_commands)
                   if os.path.basename(f).startswith("part-")]
    assert len(part_inputs) == 250
    assert set(part_inputs) == set(created)


def test_merge_info_empty_info_skipped(tmp_path, captured_commands):
    """空 info 文件跳过, 不参与合并"""
    info_dir = tmp_path / "infos"
    info_dir.mkdir()
    created = _make_info_files(str(info_dir), 5)
    open(os.path.join(str(info_dir), "empty.info"), "w").close()

    m.merge_info(str(info_dir), str(tmp_path / "coverage.info"))

    part_inputs = [f for f in _input_files_from_commands(captured_commands)
                   if os.path.basename(f).startswith("part-")]
    assert set(part_inputs) == set(created)


def test_diff_status_codes_distinct():
    """失败码必须与成功码不同值, 否则失败落入成功分支"""
    assert m.GENERATE_DIFF_FAIL != m.GENERATE_DIFF_SUCC
    assert m.NO_NEED_TOCOVER != m.GENERATE_DIFF_SUCC
    assert m.NO_NEED_TOCOVER != m.GENERATE_DIFF_FAIL


@pytest.fixture
def restore_cwd():
    cwd = os.getcwd()
    yield
    os.chdir(cwd)


def test_make_diff_file_failure_returns_fail(tmp_path, monkeypatch, restore_cwd):
    """git diff 执行失败返回 GENERATE_DIFF_FAIL, 不得等于成功码"""
    work_dir = tmp_path / "ws"
    (work_dir / "conv").mkdir(parents=True)
    code_file = work_dir / "conv" / "foo.cpp"
    code_file.write_text("int foo() { return 0; }\n")
    info_path = tmp_path / "coverage.info"
    info_path.write_text("SF:%s/conv/foo.cpp\n" % work_dir)

    def fake_execute(cmd, *args, **kwargs):
        assert "git diff" in cmd
        return False, ["simulated git diff failure"]

    monkeypatch.setattr(m.change_xml, "execute", fake_execute)

    result, _ = m.make_diff_file(
        str(info_path), str(tmp_path / "out"), str(work_dir),
        ["foo.cpp"], "master", "conv", "true")
    assert result == m.GENERATE_DIFF_FAIL
    assert result != m.GENERATE_DIFF_SUCC


@pytest.mark.parametrize("path, expected", [
    ("moe/op_a/tests/ut/op_host/test_op_a.cpp", True),
    ("tests/ut/op_host/test_op_a.cpp", True),
    ("moe/op_a/examples/test_aclnn_op_a.cpp", True),
    ("examples/add_example/main.cpp", True),
    ("moe/op_a/op_host/op_a.cpp", False),
    ("moe/op_a/tests_util/util.cpp", False),
    ("moe/op_a/examples_util/util.cpp", False),
])
def test_is_test_source(path, expected):
    """路径中含 tests 或 examples 目录段才算测试/示例源文件, tests_util 这类同前缀目录不算"""
    assert m.is_test_source(path) is expected


def test_filter_need_cover_code_excludes_test_sources(tmp_path, monkeypatch):
    """只改 UT/示例的 PR: tests/ 与 examples/ 下的源文件不进入增量覆盖率名单, 业务源文件保留"""
    work_dir = tmp_path / "ws"
    component = "ops-transformer"
    changed = [
        "moe/op_a/tests/ut/op_host/test_op_a.cpp",
        "moe/op_a/examples/test_aclnn_op_a.cpp",
        "moe/op_a/op_host/op_a.cpp",
        "moe/op_a/op_host/op_a.cc",
    ]
    for rel in changed:
        p = work_dir / component / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("int x;\n")
    monkeypatch.setattr(m.get_classify_rule, "get_classify_rule",
                        lambda a, b: (0, [".cpp", ".cc"]))
    monkeypatch.setattr(m.get_classify_rule, "get_yaml_classify_rule",
                        lambda a, b: (0, [".cpp", ".cc"]))

    ret, need_cover = m.filter_need_cover_code(
        str(work_dir), str(tmp_path / "x_field.txt"), [component],
        str(tmp_path / "no_blacklist.txt"), changed, component, [component])

    assert ret is True
    assert sorted(need_cover) == ["moe/op_a/op_host/op_a.cc", "moe/op_a/op_host/op_a.cpp"]


def test_make_diff_file_empty_filter_list_skips_check(tmp_path, monkeypatch, restore_cwd):
    """增量名单为空(如只改 UT): 直接返回 NO_NEED_TOCOVER, 不因 coverage.info 缺文件退出"""
    monkeypatch.setattr(m, "get_lcov_file_from_info", lambda info, work_dir, name: [])

    result, _ = m.make_diff_file(
        "x.info", str(tmp_path / "out"), str(tmp_path), [], "master", "ops-transformer", "true")

    assert result == m.NO_NEED_TOCOVER


@pytest.mark.parametrize("rc_config, expected_code", [("True", -1), ("false", 0)])
def test_make_diff_file_missing_in_coverage_follows_rc(tmp_path, monkeypatch, restore_cwd,
                                                      rc_config, expected_code):
    """改动文件在 coverage.info 中缺失: 拦截标记为 True 时退出 -1, 为 false 时退出 0"""
    monkeypatch.setattr(m, "get_lcov_file_from_info", lambda info, work_dir, name: [])

    with pytest.raises(SystemExit) as ei:
        m.make_diff_file(
            "x.info", str(tmp_path / "out"), str(tmp_path),
            ["foo.cpp"], "master", "conv", rc_config)

    assert ei.value.code == expected_code
