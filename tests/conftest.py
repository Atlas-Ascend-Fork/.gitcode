"""pytest 公共配置: 把 actions/ 各脚本目录加入 import 路径, 便于测试直接 import 被测模块。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 需要 import 的 action 脚本目录
SCRIPT_DIRS = [
    os.path.join(ROOT, "actions", "query-pipeline", "dist"),
    os.path.join(ROOT, "actions", "pre-pipeline", "dist"),
    os.path.join(ROOT, "actions", "check-pr", "dist"),
    os.path.join(ROOT, "actions", "download-logs", "dist"),
    os.path.join(ROOT, "actions", "staticcheck", "dist", "staticcheck"),
    os.path.join(ROOT, "actions", "ut-cov-report", "dist", "ut"),
    os.path.join(ROOT, "scripts", "apig_sdk"),
    os.path.join(ROOT, "scripts"),
]
for d in SCRIPT_DIRS:
    if d not in sys.path:
        sys.path.insert(0, d)
