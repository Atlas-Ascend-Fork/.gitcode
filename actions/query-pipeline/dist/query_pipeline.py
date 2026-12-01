#!/usr/bin/env python3
"""GitCode API 查询流水线执行情况"""

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import zipfile

API_BASE = "https://api.gitcode.com"
PR_LABELS_URL = "https://api.gitcode.com/api/v5/repos/{0}/{1}/pulls/{2}/labels"

STATUS_ICON = {
    "COMPLETED": "✅",
    "SUCCEEDED": "✅",
    "SUCCESS": "✅",
    "FAILED": "❌",
    "FAILURE": "❌",
    "CANCELED": "⏹️",
    "CANCELLED": "⏹️",
    "SKIPPED": "⏭️",
    "IGNORED": "⏭️",
    "RUNNING": "⏳",
    "QUEUED": "⏸️",
    "PENDING": "⏸️",
}

FAILED_STATUSES = {"FAILED", "FAILURE"}

LABEL_PASS = "ci-pipeline-passed"
LABEL_FAIL = "ci-pipeline-failed"
LABEL_RUNNING = "ci-pipeline-running"
LABEL_API_PASS = "api-check-pass"
LABEL_API_FAILED = "api-check-failed"
LABEL_API_LEGACY_SUCCESS = "api-check-success"
SUCCESS_STATUSES = {"COMPLETED", "SUCCEEDED", "SUCCESS"}
API_CHECK_LEVEL_RE = re.compile(r"API_CHECK_LEVEL=(error|warn|info)", re.IGNORECASE)


def api_get(url, token):
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"API 请求失败: HTTP {e.code}")
        print(e.read().decode("utf-8"))
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"网络请求失败: {e.reason}")
        sys.exit(1)


def api_request(url, token, method="GET", data=None):
    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    if data is not None:
        req.data = json.dumps(data).encode("utf-8")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        print(f"网络请求失败: {e.reason}")
        return -1, str(e.reason)


def get_pr_labels(owner, repo, pr_number, token):
    url = f"{PR_LABELS_URL.format(owner, repo, pr_number)}?access_token={token}&page=1&per_page=100"
    status, body = api_request(url, token, "GET")
    if status == 200 and isinstance(body, list):
        return [item.get("name", "") for item in body]
    print(f"获取 PR 标签列表失败: HTTP {status}")
    return []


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


def download_job_log(owner, repo, run_id, job_id, token):
    """下载单个 Job 日志，返回 zip/text bytes；失败返回 None。"""
    url = f"{API_BASE}/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}/jobs/{job_id}/download_log"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    opener = urllib.request.build_opener(urllib.request.HTTPRedirectHandler)
    try:
        with opener.open(req, timeout=60) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print(f"  api-check 日志下载失败: HTTP {e.code}")
        return None
    except urllib.error.URLError as e:
        print(f"  api-check 日志下载失败: {e.reason}")
        return None


def extract_log_text(log_bytes):
    """兼容 zip 和纯文本日志。"""
    if not log_bytes:
        return ""
    try:
        zf = zipfile.ZipFile(io.BytesIO(log_bytes))
    except zipfile.BadZipFile:
        return log_bytes.decode("utf-8", errors="replace")
    parts = []
    for name in sorted(zf.namelist()):
        if name.endswith("/"):
            continue
        try:
            parts.append(zf.read(name).decode("utf-8", errors="replace"))
        except Exception:
            continue
    return "\n".join(parts)


def find_api_check_jobs(jobs):
    """查找 api-check 任务，兼容 api_check/api-check/JOB_api_check 等 identifier。"""
    matched = []
    for job in jobs:
        ident = str(job.get("identifier", "")).lower()
        name = str(job.get("name", "")).lower()
        if "api_check" in ident or "api-check" in ident or "api_check" in name or "api-check" in name:
            matched.append(job)
    return matched


def read_api_check_level(owner, repo, run_id, jobs, token):
    """从 api-check 任务日志中的标记读取有效级别；任务失败/日志缺失时返回空。"""
    api_jobs = find_api_check_jobs(jobs)
    if not api_jobs:
        print("  未找到 api-check 任务，跳过 API 标签")
        return ""
    if any(j.get("status") not in SUCCESS_STATUSES for j in api_jobs):
        print("  api-check 任务未成功，跳过 API 标签")
        return ""

    levels = []
    for job in api_jobs:
        job_id = job.get("id")
        if not job_id:
            continue
        log_bytes = download_job_log(owner, repo, run_id, job_id, token)
        text = extract_log_text(log_bytes)
        matches = API_CHECK_LEVEL_RE.findall(text)
        if matches:
            levels.append(matches[-1].lower())
    if not levels or any(level not in ("error", "warn", "info") for level in levels):
        print("  api-check 日志中未找到有效级别，跳过 API 标签")
        return ""
    if "warn" in levels:
        return "warn"
    if "error" in levels:
        return "error"
    return "info"


def apply_label_by_jobs(owner, repo, pr_number, jobs, token, run_id):
    if not pr_number:
        return
    print(f"\n{'=' * 70}")
    print("  根据任务执行结果打标签")
    print(f"{'=' * 70}")
    print(f"  PR: #{pr_number}  任务总数: {len(jobs)}")
    success_statuses = SUCCESS_STATUSES
    neutral_statuses = {"SKIPPED", "IGNORED"}  # INIT(未执行)不算跳过, 有 INIT 即非成功
    failed_jobs = [j for j in jobs if j.get("status") in FAILED_STATUSES]
    non_success_jobs = [j for j in jobs if j.get("status") not in success_statuses and j.get("status") not in neutral_statuses]
    api_level = read_api_check_level(owner, repo, run_id, jobs, token)
    # 批量移除旧 CI 标签，API 标签逐个移除以兼容标签不存在的情况
    remove_pr_labels_batch(owner, repo, pr_number, [LABEL_PASS, LABEL_FAIL, LABEL_RUNNING], token)
    for label in (LABEL_API_PASS, LABEL_API_FAILED, LABEL_API_LEGACY_SUCCESS):
        remove_pr_label(owner, repo, pr_number, label, token)
    if non_success_jobs:
        print(f"  非成功任务数: {len(non_success_jobs)} (失败: {len(failed_jobs)})")
        for j in non_success_jobs:
            print(f"    {j.get('display_name', j.get('name', 'N/A'))}: {j.get('status', 'N/A')}")
        add_pr_label(owner, repo, pr_number, LABEL_FAIL, token)
    else:
        skipped = [j for j in jobs if j.get("status") in neutral_statuses]
        if skipped:
            print(f"  跳过/忽略的任务数: {len(skipped)} (不影响标签)")
        print(f"  全部任务成功")
        add_pr_label(owner, repo, pr_number, LABEL_PASS, token)
    if api_level == "warn":
        add_pr_label(owner, repo, pr_number, LABEL_API_FAILED, token)
    elif api_level == "info":
        add_pr_label(owner, repo, pr_number, LABEL_API_PASS, token)
    else:
        print("  api-check 无成功级别，不添加 API 标签")
    print()


def is_preblocked_run(failed_jobs):
    """前置拦截判定: 失败 Job 仅有 PreBuild_pipeline(pre-pipeline 步骤: 权限拒绝/PR冲突)。
    这类失败发生在触发入口(流水线执行前), 已在 PR 评论区给用户提示, 不应计入门禁失败,
    也不应翻转 ci-pipeline-* 标签(保留最近一次合法触发终态)。排除偶发环境(API限流等不 exit)。"""
    if not failed_jobs:
        return False
    PREBUILD_NAMES = {"PreBuild_pipeline", "pre_pipeline"}
    PREBUILD_IDENTS = {"JOB_pre_1", "job_pre_1"}
    return all(
        (j.get("name") in PREBUILD_NAMES) or (j.get("identifier") in PREBUILD_IDENTS)
        for j in failed_jobs
    )


def ts_to_str(ts):
    if not ts or ts <= 0:
        return "N/A"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts / 1000))


def ms_to_str(ms):
    if not ms or ms <= 0:
        return "-"
    if ms < 60000:
        return f"{ms / 1000:.1f}s"
    m, s = divmod(ms // 1000, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}h{m}m{s}s"
    return f"{m}m{s}s"


def query_run_detail(owner, repo, run_id, token):
    url = f"{API_BASE}/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}"
    return api_get(url, token)


def query_jobs(owner, repo, run_id, token):
    url = f"{API_BASE}/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}/jobs"
    return api_get(url, token)


def print_run_detail(data):
    print("=" * 70)
    print("  流水线运行详情")
    print("=" * 70)
    print(f"  名称:     {data.get('workflow_name', 'N/A')}")
    print(f"  状态:     {data.get('status', 'N/A')}")
    print(f"  运行编号: #{data.get('run_number', 'N/A')}")
    print(f"  分支:     {data.get('head_branch', 'N/A')}")
    print(f"  事件:     {data.get('event', 'N/A')}")
    sha = data.get("head_sha", "")
    print(f"  提交 SHA: {sha[:12] if sha else 'N/A'}")
    pr_id = data.get("pull_request_id", "")
    if pr_id:
        print(f"  PR 编号:  #{pr_id}")
    actor = data.get("actor", {})
    actor_name = actor.get("login", "N/A") if isinstance(actor, dict) else str(actor)
    print(f"  触发者:   {actor_name}")
    print(f"  开始时间: {ts_to_str(data.get('start_time'))}")
    print(f"  结束时间: {ts_to_str(data.get('end_time'))}")

    stages = data.get("stages", [])
    if stages:
        normal_stages = [s for s in stages if s.get("identifier") != "post_pipeline_stage" and s.get("category") != "post"]
        print(f"\n  阶段执行情况 ({len(normal_stages)} 个阶段):")
        print(f"  {'阶段名称':<20} {'状态':<14} {'开始时间':<22} {'结束时间'}")
        print(f"  {'-' * 20} {'-' * 14} {'-' * 22} {'-' * 22}")
        for stage in normal_stages:
            s_name = stage.get("name", "N/A")
            s_status = stage.get("status", "N/A")
            s_start = ts_to_str(stage.get("start_time"))
            s_end = ts_to_str(stage.get("end_time"))
            icon = STATUS_ICON.get(s_status, "⏳")
            print(f"  {icon} {s_name:<17} {s_status:<14} {s_start:<22} {s_end}")

    print()


def print_jobs(jobs_data, run_detail=None):
    all_jobs = jobs_data if isinstance(jobs_data, list) else jobs_data.get("jobs", [])

    # 过滤掉后处理阶段的 Job 和 workflow_call 类型的父 Job
    # 后处理 Job 的 identifier 为 job_post 或属于 post 阶段
    post_job_ids = set()
    if run_detail:
        for stage in run_detail.get("stages", []):
            if stage.get("identifier") == "post_pipeline_stage" or stage.get("category") == "post":
                for j in stage.get("jobs", []):
                    post_job_ids.add(j.get("identifier"))

    # 从 workflow_call 父 Job 构建 identifier -> name 映射
    parent_names = {}
    for j in all_jobs:
        if j.get("job_type") == "workflow_call":
            parent_names[j.get("identifier", "")] = j.get("name", "")

    jobs = []
    for j in all_jobs:
        if j.get("identifier") in post_job_ids or j.get("identifier") == "job_post":
            continue
        if j.get("job_type") == "workflow_call":
            continue
        # 如果是子 Job，用父 Job 名称做前缀，避免同名混淆
        ident = j.get("identifier", "")
        if "_" in ident:
            parts = ident.rsplit("_", 1)
            if parts[0] in parent_names and parts[1].isdigit():
                j = dict(j)
                parent_name = parent_names[parts[0]]
                j["display_name"] = f"{parent_name} / {j.get('name', 'N/A')}"
            else:
                j = dict(j)
                j["display_name"] = j.get("name", "N/A")
        else:
            j = dict(j)
            j["display_name"] = j.get("name", "N/A")
        jobs.append(j)

    print("=" * 70)
    print(f"  任务执行结果 (共 {len(jobs)} 个任务)")
    print("=" * 70)

    print(f"  {'任务名称':<55} {'状态':<14} {'耗时'}")
    print(f"  {'-' * 55} {'-' * 14} {'-' * 12}")

    success = failed = skipped = other = 0
    for job in jobs:
        name = job.get("display_name", "N/A")
        status = job.get("status", "N/A")
        cost = job.get("execute_cost_time", 0)
        icon = STATUS_ICON.get(status, "⏳")
        print(f"  {icon} {name:<52} {status:<14} {ms_to_str(cost)}")

        if status in ("COMPLETED", "SUCCEEDED", "SUCCESS"):
            success += 1
        elif status in ("FAILED", "FAILURE"):
            failed += 1
        elif status in ("SKIPPED", "IGNORED"):
            skipped += 1
        elif status == "INIT":
            other += 1
        else:
            other += 1

    print(f"  {'-' * 55} {'-' * 14} {'-' * 12}")
    print(f"  ✅ 完成: {success}  ❌ 失败: {failed}  ⏭️ 跳过: {skipped}  其他: {other}")
    print()
    return jobs


def parse_url(url):
    """从流水线页面 URL 提取 owner/repo/run_id"""
    pattern = r"gitcode\.com/([^/]+)/([^/]+)/actions/runs/([a-f0-9]+)"
    m = re.search(pattern, url)
    if not m:
        print(f"无法从 URL 解析流水线参数: {url}")
        sys.exit(1)
    return m.group(1), m.group(2), m.group(3)


def main():
    parser = argparse.ArgumentParser(description="查询 GitCode 流水线执行情况")
    parser.add_argument("--owner", help="仓库所属组织/用户")
    parser.add_argument("--repo", help="仓库名称")
    parser.add_argument("--run-id", help="流水线运行 ID")
    parser.add_argument("--url", help="流水线页面 URL（与 owner/repo/run-id 二选一）")
    parser.add_argument("--token", required=True, help="GitCode 个人访问令牌")
    parser.add_argument("--json", action="store_true", help="输出原始 JSON")
    parser.add_argument("--pr-number", default=None, help="PR 编号，传入后根据任务执行结果打标签")
    parser.add_argument("--apply-label", action="store_true", help="是否执行打标签逻辑")

    args = parser.parse_args()

    if args.url:
        args.owner, args.repo, args.run_id = parse_url(args.url)
    elif not all([args.owner, args.repo, args.run_id]):
        parser.error("请提供 --url 或同时提供 --owner --repo --run-id")

    run_detail = query_run_detail(args.owner, args.repo, args.run_id, args.token)
    jobs_data = query_jobs(args.owner, args.repo, args.run_id, args.token)

    if args.json:
        print("=== Run Detail ===")
        print(json.dumps(run_detail, indent=2, ensure_ascii=False))
        print("\n=== Jobs ===")
        print(json.dumps(jobs_data, indent=2, ensure_ascii=False))
        return

    print_run_detail(run_detail)
    jobs = print_jobs(jobs_data, run_detail)

    # 列出失败的 Job 供进一步查看
    failed_jobs = [j for j in jobs if j.get("status") in ("FAILED", "FAILURE")]
    if failed_jobs:
        print("  失败的 Job (可用 --job-id 查看详情):")
        for j in failed_jobs:
            print(f"    {j.get('name', 'N/A')}  ->  {j.get('id', 'N/A')}")
        print()

    # 输出 pipeline_failed 供后续步骤消费(如 failure-analyze):
    #   true=存在失败 job; false=无失败; preblocked=仅 PreBuild_pipeline 失败(权限拒绝/PR冲突, 触发入口拦截); 未输出=本步骤自身异常
    preblocked = is_preblocked_run(failed_jobs)
    out_file = os.environ.get("ATOMGIT_OUTPUT")
    if out_file:
        with open(out_file, "a", encoding="utf-8") as f:
            f.write("pipeline_failed=%s\n" % ("preblocked" if preblocked else ("true" if failed_jobs else "false")))

    # 根据 PR 编号和任务执行结果打标签
    # 前置拦截(权限拒绝/PR冲突): 不翻转 ci-pipeline-* 标签, 保留 PR 最近一次合法触发终态
    if preblocked:
        print("  前置拦截(仅 PreBuild_pipeline 失败: 权限拒绝/PR冲突), 跳过标签翻转, 保留最近一次合法门禁终态")
    elif args.apply_label and args.pr_number:
        apply_label_by_jobs(args.owner, args.repo, args.pr_number, jobs, args.token, args.run_id)


if __name__ == "__main__":
    main()
