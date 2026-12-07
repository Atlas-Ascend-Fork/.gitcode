"""ut-cov-report get_ai_inc_cov 测试: info 分批合并不丢文件 + diff 状态码区分"""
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
        ["foo.cpp"], "master", "conv")

    assert result == m.GENERATE_DIFF_FAIL
    assert result != m.GENERATE_DIFF_SUCC
