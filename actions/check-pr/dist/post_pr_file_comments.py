#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将 md 双语检查结果以文件级评论发表到 GitCode PR（不拦截流水线）。

- 官方 API POST /repos/{owner}/{repo}/pulls/{n}/comments：
  path + position_type="binary" 为文件级评论（挂在变更文件本身，
  不锚定具体代码行——行内评论的 position 须落在服务端 diff 可评论行上，
  实测 hunk 上下文行会被 400 拒绝，故用文件级）。
- 发送前 GET 已有评论按 body 整文防重（GET 响应无 path 字段，但本脚本
  评论正文内嵌文件路径、按文件唯一）；发送后 GET 回查确认落库。
- 文件级被拒（400/404/422，如 path 不在 PR 变更中）时降级发仅含 body 的
  普通评论；401/403 终止；429/网络错误重试（最多 3 次尝试）。

用法：python3 post_pr_file_comments.py <owner> <repo> <pr_number> <comments.json>
comments.json 为 check_md_files.py 写入的结果文件（取其中 "comments" 数组）。
token 环境变量（需 PR 评论写权限）：ACCESS_TOKEN / gitcode_access_token / GIT_TOKEN
退出码：0 全部送达或已存在；1 存在失败。调用方仅记日志，不拦截流水线。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.gitcode.com/api/v5/repos"
TIMEOUT = 60
MAX_ATTEMPTS = 3     # 429 / 网络错误的最多尝试次数
LIST_PAGES = 10      # 已有评论分页上限（每页 100 条）
POST_INTERVAL = 0.5  # 相邻评论提交间隔（秒），避免触发限流


def http(method, url, token, payload=None):
    """GitCode API 请求：返回 (http_code, 解析后的 JSON 或原始文本)。

    429（被服务端明确拒绝）与网络异常（请求未送达）时可安全重试。
    """
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Content-Type", "application/json;charset=UTF-8")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                code = resp.status
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", errors="replace")
            code = e.code
        except Exception as e:
            if attempt < MAX_ATTEMPTS:
                time.sleep(2)
                continue
            return -1, f"network error: {e}"
        if code == 429 and attempt < MAX_ATTEMPTS:
            time.sleep(2)
            continue
        try:
            return code, json.loads(text)
        except ValueError:
            return code, text


def existing_bodies(owner, repo, pr_number, token):
    """分页拉取 PR 已有评论，返回 body 集合；失败返回 None"""
    bodies = set()
    for page in range(1, LIST_PAGES + 1):
        url = f"{API}/{owner}/{repo}/pulls/{pr_number}/comments?per_page=100&page={page}"
        code, data = http("GET", url, token)
        if code != 200 or not isinstance(data, list):
            print(f"[ERROR] 获取 PR#{pr_number} 已有评论失败(HTTP {code}): {str(data)[:200]}")
            return None
        bodies.update(e.get("body") for e in data if isinstance(e, dict))
        if len(data) < 100:
            return bodies
    print(f"[WARN] 已有评论超过 {LIST_PAGES * 100} 条，防重与回查仅基于已拉取部分")
    return bodies


def load_comments(json_file):
    """读取 check_md_files.py 写入的评论载荷（取 comments 数组）"""
    with open(json_file, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["comments"]


def main():
    if len(sys.argv) != 5:
        print("Usage: python3 post_pr_file_comments.py "
              "<owner> <repo> <pr_number> <comments.json>")
        return 1
    owner, repo, pr_number, json_file = sys.argv[1:5]
    token = (os.environ.get("ACCESS_TOKEN")
             or os.environ.get("gitcode_access_token")
             or os.environ.get("GIT_TOKEN") or "")
    if not (owner and repo and pr_number):
        print(f"[ERROR] 参数缺失: owner={owner!r}, repo={repo!r}, pr_number={pr_number!r}")
        return 1
    if not token:
        print("[ERROR] 未配置 GitCode API token"
              "（环境变量 ACCESS_TOKEN/gitcode_access_token/GIT_TOKEN），跳过评论发送")
        return 1

    try:
        comments = load_comments(json_file)
    except Exception as e:
        print(f"[ERROR] 读取评论载荷文件失败: {json_file} | {e}")
        return 1
    if not comments:
        print("[INFO] 无待发送的文件评论，跳过")
        return 0

    # 1. 防重：相同 body 已评论过则跳过，避免 CI 多次触发重复评论
    bodies = existing_bodies(owner, repo, pr_number, token)
    if bodies is None:
        print("[ERROR] 无法获取已有评论，为避免重复评论终止发送（不拦截流水线）")
        return 1
    to_send = [c for c in comments if c["body"] not in bodies]
    skipped = len(comments) - len(to_send)
    if not to_send:
        print(f"[INFO] 全部 {skipped} 条评论均已存在（防重跳过），无需发送")
        return 0
    print(f"[INFO] 准备向 {owner}/{repo} PR#{pr_number} 发送 {len(to_send)} 条文件级评论"
          f"（防重跳过 {skipped}）")

    # 2. 逐条发送：文件级评论被拒时降级为普通评论
    url = f"{API}/{owner}/{repo}/pulls/{pr_number}/comments"
    sent = []      # 已提交的文件级评论，待回查
    degraded = 0   # 降级为普通评论成功的条数
    failed = 0
    for index, comment in enumerate(to_send):
        remaining = len(to_send) - index
        code, body = http("POST", url, token, {"body": comment["body"],
                                               "path": comment["path"],
                                               "position_type": "binary"})
        if code == 201:
            print(f"[INFO] 文件级评论已提交: {comment['path']}")
            sent.append(comment)
        elif code in (400, 404, 422):
            # path 不在 PR 变更中等情况：降级发仅含 body 的普通 PR 评论
            print(f"[WARN] 文件级评论被拒(HTTP {code}): {comment['path']} | "
                  f"{str(body)[:150]}，降级为普通评论")
            code2, body2 = http("POST", url, token, {"body": comment["body"]})
            if code2 == 201:
                print(f"[INFO] 降级普通评论已提交: {comment['path']}")
                degraded += 1
            elif code2 in (401, 403):
                print(f"[ERROR] token 无权限发表评论(HTTP {code2})，终止剩余评论发送 | "
                      f"{str(body2)[:150]}")
                failed += remaining
                break
            else:
                print(f"[ERROR] 降级普通评论发送失败(HTTP {code2}): {comment['path']} | "
                      f"{str(body2)[:150]}")
                failed += 1
        elif code in (401, 403):
            print(f"[ERROR] token 无权限发表评论(HTTP {code})，终止剩余评论发送 | "
                  f"{str(body)[:150]}")
            failed += remaining
            break
        else:
            print(f"[ERROR] 文件级评论发送失败(HTTP {code}): {comment['path']} | "
                  f"{str(body)[:150]}")
            failed += 1
        time.sleep(POST_INTERVAL)

    # 3. 回查：POST 201 响应字段不可信，GET 确认已提交评论落库
    confirmed = len(sent)
    if sent:
        after = existing_bodies(owner, repo, pr_number, token)
        if after is None:
            print(f"[WARN] 回查失败，{len(sent)} 条文件级评论落点未确认（不拦截流水线）")
        else:
            missing = [c for c in sent if c["body"] not in after]
            if missing:
                confirmed -= len(missing)
                failed += len(missing)
                print(f"[ERROR] 回查发现 {len(missing)} 条文件级评论未落库: "
                      f"{', '.join(c['path'] for c in missing)}")

    # 4. 汇总
    if failed:
        print(f"[ERROR] 评论发送完成：文件级 {confirmed}，降级普通 {degraded}，"
              f"防重跳过 {skipped}，失败 {failed}（均不拦截流水线）")
        return 1
    print(f"[INFO] ✅ 评论发送完成：文件级 {confirmed}，降级普通 {degraded}，防重跳过 {skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
