# -*- coding: utf-8 -*-
"""检查 PR 中的修改文件是否缺少对应的中英文双语版本。

检查不拦截流水线：发现双语问题时退出码仍为 1（供调用方感知），
同时将文件评论载荷写入 <workspace>/md_bilingual_check_result.json，
由 post_pr_file_comments.py 以 PR 文件级评论方式提示。
"""
from __future__ import annotations
import fnmatch
import json
import logging
import sys
from pathlib import Path

import yaml

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s | %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger(__name__)

ALL_ENGLISH_SKIP_EXCLUDED_REPOS = set()

# 检查结果文件（文件评论载荷）：写在 workspace 下，由调用方发送到 PR
RESULT_FILE_NAME = "md_bilingual_check_result.json"

# 单次最多生成的文件评论条数，防止大 PR 评论刷屏
MAX_FILE_COMMENTS = 50


def is_english_md(file_path: str) -> bool:
    """英文文档判定：路径含 en 目录段（en/*.md），或文件名以 _en.md 结尾"""
    parts = file_path.replace("\\", "/").split("/")
    if "en" in parts[:-1]:
        return True
    return file_path.endswith("_en.md")


def read_pr_file(pr_file: str) -> list[str]:
    """读取 PR 文件列表（git diff --name-status 格式），仅保留 .md 文件"""
    p = Path(pr_file)
    if not p.is_file():
        logger.error("PR 文件不存在: %s", pr_file)
        return []

    md_list = []
    with open(p, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line[0] not in ("A", "M", "U", "C", "R"):
                continue
            parts = line.split("\t")
            if line.startswith("R"):
                if len(parts) >= 3:
                    file_path = parts[2].strip()
                else:
                    continue
            else:
                if len(parts) >= 2:
                    file_path = parts[1].strip()
                else:
                    continue
            if file_path.endswith(".md"):
                md_list.append(file_path)

    logger.info("从 PR 文件中读取到 %d 个 .md 文件", len(md_list))
    return md_list


def _pick_branch(cfg, branch: str) -> list[str]:
    """按分支提取屏蔽路径：显式配置的分支键（含 master）优先；
    分支未配置时先回退 master 键，master 也未配置再回退到 '*'；list 视为旧格式（全分支生效）"""
    if isinstance(cfg, dict):
        if branch in cfg:
            return list(cfg[branch])
        if "master" in cfg:
            return list(cfg["master"])
        return list(cfg.get("*", []))
    if isinstance(cfg, list):
        return list(cfg)
    return []


def read_yaml(md_yaml: str, repo: str, branch: str) -> list[str]:
    """读取 YAML 配置，合并 common 和指定 repo+branch 的屏蔽路径"""
    p = Path(md_yaml)
    if not p.is_file():
        logger.error("YAML 配置不存在: %s", md_yaml)
        return []

    with open(p, "r", encoding="utf-8") as f:
        content = yaml.safe_load(f) or {}

    common_paths = _pick_branch(content.get("common"), branch)
    repo_paths = _pick_branch(content.get(repo), branch)
    all_paths = common_paths + repo_paths

    logger.info("加载屏蔽路径 %d 条 (common=%d, %s@%s=%d)",
                len(all_paths),
                len(common_paths),
                repo,
                branch,
                len(repo_paths))
    return all_paths


def is_in_paths(file_path: str, ref_paths: list[str], workspace: Path) -> bool:
    """判断 file_path 是否在 ref_paths 中某个路径下（含自身）；
    ref 含通配符（* ? [）时按 fnmatch 对相对路径整体匹配"""
    p = (workspace / file_path).resolve()
    norm = file_path.replace("\\", "/")
    for ref in ref_paths:
        if any(ch in ref for ch in "*?["):
            if fnmatch.fnmatch(norm, ref):
                return True
            continue
        r = (workspace / ref).resolve()
        if p == r or r in p.parents:
            return True
    return False


def _get_pair_path(original: Path) -> Path | None:
    """根据原始路径生成对应的双语配对路径"""
    parts = list(original.parts)

    # 1. 目录级双语：zh/ ↔ en/
    if "zh" in parts:
        new_parts = ["en" if part == "zh" else part for part in parts]
        return Path(*new_parts)
    if "en" in parts:
        new_parts = ["zh" if part == "en" else part for part in parts]
        return Path(*new_parts)

    # 2. 文件名后缀级双语：xxx.md ↔ xxx_en.md
    stem = original.stem
    suffix = original.suffix  # e.g., ".md"

    if stem.endswith("_en"):
        # xxx_en.md → xxx.md
        return original.with_stem(stem[:-3])  # 去掉 "_en"
    elif stem.endswith("_zh"):
        # xxx_zh.md → xxx.md (如果你们也有 _zh 后缀的约定)
        return original.with_stem(stem[:-3])
    else:
        # xxx.md → xxx_en.md
        return original.with_stem(f"{stem}_en")


def check_md_files(
    mdlist: list[str],
    repo_md: list[str],
    workspace: Path,
    skip_english: bool = False,
) -> list[dict]:
    """检查 MD 文件的双语配对完整性，返回问题明细列表

    每个元素形如 {"path": 被修改文件, "pair": 对应双语版本, "reasons": [问题描述]}
    """
    issues: dict[str, dict] = {}
    skipped_english = 0

    md_set = set(mdlist)
    for md in mdlist:
        if skip_english and is_english_md(md):
            skipped_english += 1
            logger.debug("英文文档，跳过检测: %s", md)
            continue

        if is_in_paths(md, repo_md, workspace):
            logger.debug("白名单跳过: %s", md)
            continue

        full_path = workspace / md
        try:
            pair_full_path = _get_pair_path(full_path)
        except Exception as e:
            logger.error("生成配对路径时发生异常: %s | 错误: %s", md, e)
            continue

        try:
            pair_rel_str = str(pair_full_path.relative_to(workspace)).replace("\\", "/")
        except ValueError:
            logger.warning("配对路径超出工作区范围: %s", pair_full_path)
            continue

        logger.info("%s 对应的另一版本为 %s", md, pair_rel_str)

        reasons = []
        if pair_rel_str not in md_set:
            logger.error("%s 被修改了，但 %s 未在本次 PR 中同步修改", md, pair_rel_str)
            reasons.append("`%s` 未在本次 PR 中同步修改" % pair_rel_str)

        if not pair_full_path.is_file():
            logger.warning("缺少双语配对文件: %s → %s", md, pair_rel_str)
            reasons.append("`%s` 在仓库中不存在" % pair_rel_str)

        if reasons:
            issues[md] = {"path": md, "pair": pair_rel_str, "reasons": reasons}
        else:
            logger.debug("配对检查通过: %s", md)

    if skipped_english:
        logger.info("按策略跳过 %d 个英文文档（en/ 或 *_en.md）", skipped_english)
    return list(issues.values())


def build_comment_payloads(issues: list[dict], workspace: Path) -> list[dict]:
    """将检查问题转换为 PR 文件级评论载荷 [{"path", "body"}]

    评论挂在 PR 变更文件本身（post_pr_file_comments.py 以
    position_type=binary 发送），不锚定具体代码行。
    """
    payloads: list[dict] = []
    for issue in issues:
        full_path = workspace / issue["path"]
        if not full_path.is_file():
            logger.error("文件不存在，无法生成文件评论: %s", issue["path"])
            continue

        body_lines = [
            "**[md 双语检查]** 本 PR 修改了 `%s`，但未修改对应的中/英文文档：" % issue["path"],
        ]
        body_lines.extend("- %s" % reason for reason in issue["reasons"])
        body_lines.append("")
        body_lines.append(
            "请同步修改对应的中/英文文档，如属误报请自行点击已解决。若应归属于豁免检查的文件，"
            "请联系doc sig将该文件添加至白名单。")
        payloads.append({"path": issue["path"], "body": "\n".join(body_lines)})

    if len(payloads) > MAX_FILE_COMMENTS:
        logger.warning("双语问题文件较多（%d 个），仅生成前 %d 条文件评论，其余见流水线日志",
                        len(payloads), MAX_FILE_COMMENTS)
        payloads = payloads[:MAX_FILE_COMMENTS]
    return payloads


def main(repo: str, branch: str, md_yaml: str, pr_file: str, workspace: str) -> int:
    """主入口函数，返回退出码（1 表示存在双语问题，载荷已写入结果文件）"""
    ws = Path(workspace)
    if not ws.is_dir():
        logger.error("WORKSPACE 目录不存在: %s", workspace)
        return 1

    md_list = read_pr_file(pr_file)
    if not md_list:
        logger.info("PR 中没有 .md 文件，跳过检查")
        return 0

    # 英文文档（en/ 或 *_en.md）逐个跳过检测
    skip_english = repo not in ALL_ENGLISH_SKIP_EXCLUDED_REPOS

    repo_md_paths = read_yaml(md_yaml, repo, branch)

    issues = check_md_files(md_list, repo_md_paths, ws, skip_english)

    # 检查结果（文件评论载荷）始终写入 workspace：检查失败时由调用方
    # check_pr.sh 交给 post_pr_file_comments.py 发送到 PR（不再拦截流水线）
    payloads = build_comment_payloads(issues, ws)
    result_file = ws / RESULT_FILE_NAME
    try:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump({"repo": repo, "branch": branch,
                       "issues": issues, "comments": payloads},
                      f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("写入检查结果文件失败: %s | %s", result_file, e)

    if issues:
        logger.error("双语配对修改检查失败，共 %d 个文件缺失对应版本；"
                     "文件评论载荷已写入 %s，由调用方发送到 PR（检查不再拦截流水线）",
                     len(issues), result_file)
        return 1

    logger.info("✅ 所有 %d 个 MD 文件双语配对检查通过", len(md_list))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 6:
        logger.error("Usage: %s <repo> <branch> <md_yaml> <pr_file> <workspace>", sys.argv[0])
        sys.exit(2)

    sys.exit(main(*sys.argv[1:]))
