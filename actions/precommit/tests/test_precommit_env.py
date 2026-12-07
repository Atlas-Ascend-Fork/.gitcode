# -*- coding: utf-8 -*-
"""PreCommitChecker 新增 hook 环境治理逻辑的单元测试。

覆盖:
  - setup_hook_env_mirrors: npm/node/git 镜像与防挂死环境变量注入及 setdefault 语义
  - log_hook_plan: hook 清单日志(python/node 分类、local/meta 跳过、坏配置容错)

运行: python3 -m unittest discover actions/precommit/tests -v
"""
import logging
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dist'))

import precommit  # noqa: E402

MIRROR_KEYS = (
    'npm_config_registry',
    'NODE_MIRROR',
    'npm_config_fetch_timeout',
    'npm_config_fetch_retries',
    'GIT_HTTP_LOW_SPEED_LIMIT',
    'GIT_HTTP_LOW_SPEED_TIME',
)


class _EnvCleanMixin(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in MIRROR_KEYS}
        for k in MIRROR_KEYS:
            os.environ.pop(k, None)
        self._cwd = os.getcwd()

    def tearDown(self):
        os.chdir(self._cwd)
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class TestSetupHookEnvMirrors(_EnvCleanMixin):
    def _checker(self):
        return precommit.PreCommitChecker('test-repo', '123')

    def test_sets_all_mirror_and_fail_fast_vars(self):
        self._checker().setup_hook_env_mirrors()
        self.assertEqual(os.environ['npm_config_registry'],
                         'https://repo.huaweicloud.com/repository/npm/')
        self.assertEqual(os.environ['NODE_MIRROR'],
                         'https://repo.huaweicloud.com/nodejs/')
        self.assertEqual(os.environ['npm_config_fetch_timeout'], '60000')
        self.assertEqual(os.environ['npm_config_fetch_retries'], '3')
        self.assertEqual(os.environ['GIT_HTTP_LOW_SPEED_LIMIT'], '1024')
        self.assertEqual(os.environ['GIT_HTTP_LOW_SPEED_TIME'], '60')

    def test_does_not_override_explicit_existing_values(self):
        os.environ['npm_config_registry'] = 'https://custom.example/npm'
        os.environ['GIT_HTTP_LOW_SPEED_TIME'] = '120'
        self._checker().setup_hook_env_mirrors()
        self.assertEqual(os.environ['npm_config_registry'], 'https://custom.example/npm')
        self.assertEqual(os.environ['GIT_HTTP_LOW_SPEED_TIME'], '120')
        self.assertEqual(os.environ['NODE_MIRROR'],
                         'https://repo.huaweicloud.com/nodejs/')

    def test_logs_mirror_configuration(self):
        with self.assertLogs(level=logging.INFO) as cm:
            self._checker().setup_hook_env_mirrors()
        self.assertTrue(any('hook 环境镜像已配置' in line for line in cm.output))


class TestLogHookPlan(_EnvCleanMixin):
    def _write_config(self, text):
        import shutil
        tmp = tempfile.mkdtemp()
        cfg = os.path.join(tmp, '.pre-commit-config.yaml')
        with open(cfg, 'w', encoding='utf-8') as f:
            f.write(text)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.chdir(tmp)
        return tmp

    def _checker(self):
        return precommit.PreCommitChecker('test-repo', '123')

    def test_reports_python_and_node_hooks(self):
        self._write_config(
            "repos:\n"
            "  - repo: https://gitcode.com/pre-commit/pre-commit-hooks\n"
            "    rev: v4.6.0\n"
            "    hooks:\n"
            "      - id: trailing-whitespace\n"
            "  - repo: https://gitcode.com/pre-commit-clang/mirrors-clang-format\n"
            "    rev: v22.1.5\n"
            "    hooks:\n"
            "      - id: clang-format\n"
            "  - repo: https://gitcode.com/gh_mirrors/ma/markdownlint-cli2\n"
            "    rev: v0.20.0\n"
            "    hooks:\n"
            "      - id: markdownlint-cli2\n")
        with self.assertLogs(level=logging.INFO) as cm:
            self._checker().log_hook_plan()
        joined = '\n'.join(cm.output)
        self.assertIn(
            '[hook-env] 将安装环境: https://gitcode.com/pre-commit/pre-commit-hooks@v4.6.0 (python)',
            joined)
        self.assertIn(
            '[hook-env] 将安装环境: https://gitcode.com/pre-commit-clang/mirrors-clang-format@v22.1.5 (python)',
            joined)
        self.assertIn(
            '[hook-env] 将安装环境: https://gitcode.com/gh_mirrors/ma/markdownlint-cli2@v0.20.0 (node)',
            joined)

    def test_skips_local_and_meta_repos(self):
        self._write_config(
            "repos:\n"
            "  - repo: local\n"
            "    hooks:\n"
            "      - id: local-check\n"
            "  - repo: meta\n"
            "    hooks:\n"
            "      - id: check-useless-excludes\n"
            "  - repo: https://gitcode.com/pre-commit/pre-commit-hooks\n"
            "    rev: v4.6.0\n"
            "    hooks:\n"
            "      - id: trailing-whitespace\n")
        with self.assertLogs(level=logging.INFO) as cm:
            self._checker().log_hook_plan()
        joined = '\n'.join(cm.output)
        self.assertNotIn('(local', joined)
        self.assertNotIn('(meta', joined)
        self.assertEqual(joined.count('[hook-env]'), 1)

    def test_tolerates_invalid_yaml(self):
        self._write_config("repos: [unclosed")
        with self.assertLogs(level=logging.INFO) as cm:
            self._checker().log_hook_plan()
        self.assertTrue(any('解析失败' in line for line in cm.output))

    def test_tolerates_missing_config(self):
        os.chdir(tempfile.mkdtemp())
        with self.assertLogs(level=logging.INFO) as cm:
            self._checker().log_hook_plan()
        self.assertTrue(any('解析失败' in line for line in cm.output))


class TestRunMethodIntact(unittest.TestCase):
    """run() 主流程完整性守卫: 防止后续改动把 helper 插进 run() 方法体导致流程被截断。"""

    def _run_source(self):
        import inspect
        return inspect.getsource(precommit.PreCommitChecker.run)

    def test_run_contains_all_pipeline_steps(self):
        src = self._run_source()
        for must in ('.pre-commit-config.yaml', 'pip3 config set',
                     'setup_hook_env_mirrors()', 'log_hook_plan()',
                     'pr_filelist_precommit.txt', 'pre-commit run',
                     'pre-commit检测结果'):
            self.assertIn(must, src, f'run() 方法缺失关键步骤: {must}')

    def test_helpers_are_sibling_methods_not_nested(self):
        src = self._run_source()
        self.assertNotIn('def setup_hook_env_mirrors', src)
        self.assertNotIn('def log_hook_plan', src)


if __name__ == '__main__':
    unittest.main()
