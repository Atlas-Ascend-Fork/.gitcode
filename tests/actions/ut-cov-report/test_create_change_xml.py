"""ut-cov-report create_change_xml 测试: execute 超时检查不被阻塞读取绕过"""
import platform
import sys
import time

import create_change_xml as m


def test_execute_success_and_output():
    ok, lines = m.execute("echo ut-cov-42-ok")
    assert ok is True
    assert any("ut-cov-42-ok" in line for line in lines)


def test_execute_large_output_multichunk():
    """输出超过单次 read1 缓冲(64KB): 多 chunk 完整累积, 不截断不丢字"""
    size = 200000
    cmd = "%s -c \"print('x' * %d)\"" % (sys.executable, size)
    ok, lines = m.execute(cmd)
    assert ok is True
    assert lines[0] == "x" * size
    assert sum(len(line) for line in lines) == size


def test_execute_timeout_fires_while_stdout_open():
    """子进程存活且持有 stdout: timeout 必须及时生效并终止子进程

    旧实现在超时检查循环内先执行无长度参数的 read(), 会阻塞到管道 EOF,
    本用例旧实现下耗时约 3s 且返回 True, 新实现下约 1s 返回 False。
    """
    delay = 3
    cmd = "%s -c \"import time; time.sleep(%d)\"" % (sys.executable, delay)
    t0 = time.time()
    ok, _ = m.execute(cmd, timeout=1)
    elapsed = time.time() - t0
    assert ok is False
    assert elapsed < delay - 0.5, "超时未及时生效: %.2fs" % elapsed


def test_execute_nonzero_exit():
    cmd = "%s -c \"import sys; sys.exit(3)\"" % sys.executable
    ok, _ = m.execute(cmd)
    assert ok is False


def test_execute_traceback_detected():
    cmd = "%s -c \"raise ValueError('boom-42')\"" % sys.executable
    ok, lines = m.execute(cmd)
    assert ok is False
    assert any("Traceback" in line for line in lines)


def test_execute_warns_when_descendant_holds_stdout(monkeypatch, capsys):
    """超时终止后仍有后代进程持有 stdout 管道: 需提示输出可能不完整, 不得等到 EOF 才返回

    Linux 下 os.killpg 只终止同进程组的进程, 用例让后代进程 fork 后 setsid 脱离进程组;
    Windows 下 terminate 只结束 shell 本身, 后代进程天然继续持有管道。
    """
    monkeypatch.setattr(m, "OUTPUT_DRAIN_WAIT", 0.5)
    if platform.system() == "Windows":
        code = "import time; time.sleep(5)"
    else:
        code = (
            "import os, time; p = os.fork(); "
            "os.setsid() if p == 0 else None; "
            "time.sleep(5) if p == 0 else time.sleep(8)"
        )
    cmd = '%s -c "%s"' % (sys.executable, code)
    t0 = time.time()
    ok, _ = m.execute(cmd, timeout=1)
    elapsed = time.time() - t0
    assert ok is False
    assert elapsed < 4, "等待后代进程关闭管道后才返回: %.2fs" % elapsed
    assert "可能不完整" in capsys.readouterr().out
