#!/usr/bin/env python3
"""流水线开始前给 PR 打上 ci-pipeline-running 标签, 并发布流水线链接评论。

限制名单协议(v1.3.0): 触发者命中 CI_TRIGGER_BLOCKLIST(workflow 传入, 逗号分隔
用户名, 大小写不敏感; 变量名沿用历史命名, 语义为限制名单)时最优先拒绝, 发布含
<!-- ci-gate:blocklisted run_id=<id> --> 标记的拒绝评论并终止, 不触碰任何标签;
下游 query-pipeline 的 is_preblocked_run 签名判定天然覆盖本路径(失败仅
PreBuild_pipeline), 标签保留最近一次合法触发终态。
"""

import argparse
import json
import re
import sys
import time
import urllib.request
import urllib.error

API_BASE = "https://api.gitcode.com"
PR_LABELS_URL = "https://api.gitcode.com/api/v5/repos/{0}/{1}/pulls/{2}/labels"
PR_COMMENT_URL = "https://api.gitcode.com/api/v5/repos/{0}/{1}/pulls/{2}/comments"
PR_INFO_URL = "https://api.gitcode.com/api/v5/repos/{0}/{1}/pulls/{2}"
PERMISSION_URL = "https://api.gitcode.com/api/v5/repos/{0}/{1}/collaborators/{2}/permission"
LABEL_RUNNING = "ci-pipeline-running"
# 可信角色白名单(子串匹配): 角色名含"维护者"(生态维护者/社区维护者等)的平台允许其触发流水线(v5 permission 粗粒度映射为 read), 放通
TRUSTED_ROLES = ("维护者",)
LABEL_PASS = "ci-pipeline-passed"
LABEL_FAIL = "ci-pipeline-failed"
LABEL_API_PASS = "api-check-pass"
LABEL_API_FAILED = "api-check-failed"


def api_request(url, token, method="GET", data=None):
    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json;charset=UTF-8")
    if data is not None:
        req.data = json.dumps(data).encode("utf-8")
    try:
        with urllib.request.urlopen(req, timeout=200) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        print(f"网络请求失败: {e.reason}")
        return -1, str(e.reason)


def post_pr_comment(owner, repo, pr_number, body, token, max_retries=1):
    url = PR_COMMENT_URL.format(owner, repo, pr_number)
    post_data = {"access_token": token, "body": body}
    for attempt in range(max_retries + 1):
        status, resp = api_request(url, token, "POST", post_data)
        if status in (200, 201, 204):
            comment_id = resp.get("note_id") if isinstance(resp, dict) else None
            print(f"✅ PR 评论发布成功, comment_id: {comment_id}")
            return True
        if status == 429 and attempt < max_retries:
            wait = 10
            print(f"⚠️ 评论触发限流，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            continue
        print(f"❌ PR 评论发布失败: HTTP {status}, {resp}")
        return False
    return False


def check_pr_conflict(owner, repo, pr_number, token):
    """检测 PR 冲突状态, 返回 (通过, 冲突描述)。
    冲突 PR 的 merge_commit_sha 不存在, pre_action 的 Checkout 会先行失败,
    故冲突检测必须在流水线最早阶段(pre-pipeline)执行。"""
    url = PR_INFO_URL.format(owner, repo, pr_number)
    status, resp = api_request(url, token)
    if status != 200 or not isinstance(resp, dict):
        print(f"WARNING: 获取 PR 信息失败(HTTP {status}), 跳过冲突检测")
        return True, ""
    conflict = (resp.get("mergeable_state") or {}).get("conflict_passed")
    if conflict is False:
        return False, f"PR #{pr_number} 与目标分支存在冲突(conflict_passed=False), 无法自动合并"
    if conflict is True:
        print(f"✅ PR #{pr_number} 无冲突(conflict_passed=True)")
    else:
        print("WARNING: 无法解析 conflict_passed 字段, 跳过冲突检测")
    return True, ""


def get_user_permission(owner, repo, username, token):
    """查询用户对仓库的权限, 返回 (ok, permission, role_name)"""
    url = PERMISSION_URL.format(owner, repo, username)
    status, resp = api_request(url, token)
    if status != 200 or not isinstance(resp, dict) or resp.get("error_code"):
        return False, None, None
    role = resp.get("role_name") or resp.get("role_name_cn") or ""
    return True, resp.get("permission", ""), role


def is_blocklisted(actor, blocklist):
    """限制名单判定: 逗号分隔用户名列表(大小写不敏感, 忽略空项)。"""
    if not blocklist or not actor:
        return False
    names = {n.strip().lower() for n in blocklist.split(",") if n.strip()}
    return actor.strip().lower() in names


def check_push_permission(owner, repo, actor, pr_author, token):
    """检查触发者权限, 返回 (通过, 失败原因)。
    通过: PR 创建者本人 / push 及以上权限 / 可信角色(见 TRUSTED_ROLES)。
    拦截: 非成员, 及 read 级其他角色(生态开发者/社区维护者等)。"""
    if not actor:
        return True, ""
    if actor == pr_author:
        return True, ""  # PR 创建者本人可触发

    ok, permission, role_name = get_user_permission(owner, repo, actor, token)
    if not ok:
        return False, f"触发者 **{actor}** 非仓库成员(需 push 及以上权限或由 PR 创建者本人触发)"
    if permission in ("push", "admin"):
        return True, ""
    if role_name and any(r in role_name for r in TRUSTED_ROLES):
        return True, ""  # 可信角色放行(如生态维护者)
    return False, f"触发者 **{actor}** 仅有 {permission} 权限(需 push 及以上权限或由 PR 创建者本人触发)"


def add_pr_label(owner, repo, pr_number, label, token, max_retries=1):
    url = f"{PR_LABELS_URL.format(owner, repo, pr_number)}?access_token={token}"
    for attempt in range(max_retries + 1):
        status, body = api_request(url, token, "POST", [label])
        if status == 201:
            print(f"✅ 打标签 [{label}] 成功")
            return True
        if status == 429 and attempt < max_retries:
            wait = 10
            print(f"⚠️ 打标签触发限流，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            continue
        print(f"❌ 打标签 [{label}] 失败: HTTP {status}, {body}")
        return False
    return False


def remove_pr_label(owner, repo, pr_number, label, token, max_retries=1):
    url = f"{PR_LABELS_URL.format(owner, repo, pr_number)}/{label}?access_token={token}"
    for attempt in range(max_retries + 1):
        status, body = api_request(url, token, "DELETE")
        if status == 204:
            print(f"✅ 移除标签 [{label}] 成功")
            return True
        if status == 429 and attempt < max_retries:
            wait = 10
            print(f"⚠️ 移除标签触发限流，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            continue
        if status == 404:
            print(f"ℹ️ 标签 [{label}] 不存在，无需移除")
            return True
        print(f"❌ 移除标签 [{label}] 失败: HTTP {status}, {body}")
        return False
    return False


def remove_pr_labels_batch(owner, repo, pr_number, labels, token, max_retries=1):
    """批量移除 PR 标签: DELETE /labels/name1,name2 (逗号分隔一次删除)"""
    if not labels:
        return True
    names = ",".join(labels)
    url = f"{PR_LABELS_URL.format(owner, repo, pr_number)}/{names}?access_token={token}"
    for attempt in range(max_retries + 1):
        status, body = api_request(url, token, "DELETE")
        if status in (200, 204):
            print(f"✅ 批量移除标签 [{names}] 成功")
            return True
        if status == 429 and attempt < max_retries:
            wait = 10
            print(f"⚠️ 批量移除标签触发限流，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            continue
        if status == 404:
            print(f"ℹ️ 标签 [{names}] 不存在，无需移除")
            return True
        print(f"❌ 批量移除标签 [{names}] 失败: HTTP {status}, {body}")
        return False
    return False


def main():
    parser = argparse.ArgumentParser(description="流水线开始前给 PR 打上 ci-pipeline-running 标签, 并发布流水线链接评论")
    parser.add_argument("--owner", required=True, help="仓库所属组织/用户")
    parser.add_argument("--repo", required=True, help="仓库名称")
    parser.add_argument("--pr_number", type=int, required=True, help="PR 编号")
    parser.add_argument("--pr_author", default="", help="PR 作者用户名(= atomgit.event.pull_request.user.login)")
    parser.add_argument("--token", required=True, help="GitCode 个人访问令牌")
    parser.add_argument("--apply_label", type=lambda x: x.lower() in ("true", "1", "yes"),
                        default=False, help="是否执行打标签逻辑")
    parser.add_argument("--run_url", default="", help="当前流水线运行链接, 传入则发布 PR 评论")
    parser.add_argument("--actor", default="", help="流水线触发者用户名, 用于目标仓库权限检查")
    parser.add_argument("--blocklist", default="", help="触发者黑名单(逗号分隔用户名, 来自 vars.CI_TRIGGER_BLOCKLIST)")
    args = parser.parse_args()

    print(f"{'=' * 70}")
    print(f"  流水线开始：PR #{args.pr_number} ({args.owner}/{args.repo})")
    print(f"{'=' * 70}")

    if not args.apply_label:
        print("apply_label 为 false，跳过打标签与评论")
        return

    # 触发者限制名单检查(最优先, 命中即拒绝): 不触碰任何标签, 之前合法触发的门禁终态不受影响
    # (下游 query-pipeline 的 is_preblocked_run 判定本路径为 preblocked, 自动跳过标签翻转与失败分析)
    if is_blocklisted(args.actor, args.blocklist):
        print(f"⛔ 触发者 {args.actor} 在限制名单中(CI_TRIGGER_BLOCKLIST), 拒绝本次触发")
        marker_run_id = ""
        if args.run_url:
            m = re.search(r"/runs/([A-Za-z0-9]+)", args.run_url)
            marker_run_id = m.group(1) if m else ""
        comment_body = (
            f"<!-- ci-gate:blocklisted run_id={marker_run_id} -->\n"
            "| ⛔ CI 门禁触发权限受限 |\n"
            "| --- |\n"
            f"**{args.actor}** 您好：由于您累计提交 PR 触发了过多 CI 资源，影响了正常开发者的 CI 使用，现已限制您的门禁触发权限。\n\n"
            "- 如有验证需要：可联系社区 committer 代为触发；\n"
            "- 如需解除限制：请在 [cann/infrastructure](https://gitcode.com/cann/infrastructure/issues) 提交 issue 说明情况与后续使用计划，经 [PMC](https://gitcode.com/cann/community/blob/master/CANN/PMC/README.md) 沟通评估后解除。\n\n"
            "本次拒绝不影响 CI 门禁状态：不产生失败分析，不改动 ci-pipeline-* 标签，门禁保留最近一次合法触发的终态。\n"
        )
        if args.run_url:
            comment_body += f"| 📋 执行详情: [点击查看流水线]({args.run_url}) |\n"
        post_pr_comment(args.owner, args.repo, args.pr_number, comment_body, args.token)
        sys.exit(1)

    # 触发者目标仓库权限检查(失败则发布失败评论并终止)
    perm_ok, perm_reason = check_push_permission(args.owner, args.repo, args.actor, args.pr_author, args.token)
    if not perm_ok:
        print(f"❌ 目标仓库权限检查不通过: {perm_reason}")
        comment_body = (
            "| ❌ CI 流水线启动失败 |\n"
            "| --- |\n"
            f"| 🚫 权限不足: {perm_reason} |\n"
            f"| 处理: 由 PR 创建者或有 push 权限的成员触发 |\n"
        )
        if args.run_url:
            comment_body += f"| 📋 执行详情: [点击查看流水线]({args.run_url}) |\n"
        post_pr_comment(args.owner, args.repo, args.pr_number, comment_body, args.token)
        sys.exit(1)

    # PR 冲突检测(冲突时后续 Checkout/get-pr 必失败, 最早阶段拦截)
    conflict_ok, conflict_reason = check_pr_conflict(args.owner, args.repo, args.pr_number, args.token)
    if not conflict_ok:
        print(f"❌ PR 冲突检测不通过: {conflict_reason}")
        comment_body = (
            "| ❌ CI 流水线启动失败 |\n"
            "| --- |\n"
            f"| ⚠️ {conflict_reason} |\n"
            f"| 处理: 请先解决 PR 与目标分支的冲突, 再重新触发流水线 |\n"
        )
        if args.run_url:
            comment_body += f"| 📋 执行详情: [点击查看流水线]({args.run_url}) |\n"
        post_pr_comment(args.owner, args.repo, args.pr_number, comment_body, args.token)
        sys.exit(1)

    # 发布流水线链接评论
    if args.run_url:
        comment_body = (
            "| 🚀 CI 流水线已启动 |\n"
            "| --- |\n"
            f"| 📋 执行详情: [点击查看流水线]({args.run_url}) |\n"
        )
        post_pr_comment(args.owner, args.repo, args.pr_number, comment_body, args.token)
    else:
        print("未传入 run_url，跳过流水线链接评论")
    print()

    # 批量移除旧 CI 标签，API 标签逐个移除以兼容标签不存在的情况
    remove_pr_labels_batch(args.owner, args.repo, args.pr_number, [LABEL_PASS, LABEL_FAIL], args.token)
    for label in (LABEL_API_PASS, LABEL_API_FAILED):
        remove_pr_label(args.owner, args.repo, args.pr_number, label, args.token)
    add_pr_label(args.owner, args.repo, args.pr_number, LABEL_RUNNING, args.token)
    print()


if __name__ == "__main__":
    main()
