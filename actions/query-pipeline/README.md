# query-pipeline

通过 GitCode OpenAPI 查询流水线运行详情和各 Job 执行结果，以格式化表格输出。支持根据任务执行结果给 PR 打标签。

## 功能

- 查询流水线整体状态（workflow 名称、分支、PR、触发者、运行时间）
- 列出所有 Job 的执行结果（名称、状态、耗时）
- 列出失败的 Job 供进一步排查
- 根据 PR 编号和任务执行结果自动打标签（流水线门禁打 `ci-pipeline-passed` / `ci-pipeline-failed`；API 检查打 `api-check-pass` / `api-check-failed`）；写标签前做 sha 一致性 + 最新 run 校验，防旧代码/旧 run 覆盖门禁状态

## 输入参数

| 参数 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `token` | 是 | - | GitCode 个人访问令牌 |
| `owner` | 否* | - | 仓库所属组织/用户 |
| `repo` | 否* | - | 仓库名称 |
| `run_id` | 否* | - | 流水线运行 ID |
| `url` | 否* | - | 流水线页面 URL（与 owner/repo/run_id 二选一） |
| `json` | 否 | `false` | 输出原始 JSON |
| `pr_number` | 否 | - | PR 编号，需配合 `apply_label` 使用 |
| `apply_label` | 否 | `false` | 是否根据任务执行结果打标签，为 `true` 时需同时传入 `pr_number` |
| `trigger_head_sha` | 否 | - | 本次 run 触发时的 PR head sha（接 `atomgit.event.pull_request.head.sha`）；与 PR 当前 head 比对，不一致不写结果标签 |

> \* `url` 与 `owner` + `repo` + `run_id` 两种方式二选一。

## 涉及的 API

| 接口 | 方法 | 路径 |
| --- | --- | --- |
| 获取流水线运行详情 | GET | `/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}` |
| 获取 Job 列表 | GET | `/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}/jobs` |
| 下载 Job 日志 | GET | `/api/v8/repos/{owner}/{repo}/actions/runs/{run_id}/jobs/{job_id}/download_log` |
| 获取 PR 详情(head.sha) | GET | `/api/v5/repos/{owner}/{repo}/pulls/{pr_number}` |
| 获取 runs 列表(最新 run 判定, 按 PR 过滤) | GET | `/api/v8/repos/{owner}/{repo}/actions/runs?pull_request_id={pr}&per_page=100` |
| 获取 PR 标签列表 | GET | `/api/v5/repos/{owner}/{repo}/pulls/{pr_number}/labels` |
| 添加 PR 标签 | POST | `/api/v5/repos/{owner}/{repo}/pulls/{pr_number}/labels` |
| 移除 PR 标签 | DELETE | `/api/v5/repos/{owner}/{repo}/pulls/{pr_number}/labels/{label}` |
| 批量移除 PR 标签 | DELETE | `/api/v5/repos/{owner}/{repo}/pulls/{pr_number}/labels/{name1,name2,...}` |

## 输出 `pipeline_failed`

供后续步骤（如 `failure-analyze`）消费的 `ATOMGIT_OUTPUT` 变量：

| 值 | 含义 |
| --- | --- |
| `false` | 无失败 Job（含 run 被取消但无失败）|
| `true` | 存在失败 Job |
| `preblocked` | 仅 `PreBuild_pipeline` 失败——触发入口拦截（权限拒绝 / PR 冲突），已在 PR 评论区提示用户 |

> `preblocked`（v1.3.0）：这类失败发生在流水线执行前，不应计入门禁失败。下游 `failure-analyze` 收到该值会跳过分析，本脚本也**不翻转任何 `ci-pipeline-*` 标签**，保留 PR 最近一次合法触发的门禁终态。

## 打标签逻辑

当 `apply_label` 为 `true` 且传入 `pr_number` 时，脚本在查询各任务执行结果后自动执行：

1. 统计所有任务的执行状态
2. 从 `api-check` 任务日志中读取 `API_CHECK_LEVEL=<level>` 标记
3. 先移除全部 CI 标签（`ci-pipeline-passed`、`ci-pipeline-failed`、`ci-pipeline-running`），并逐个移除 `api-check-pass`、`api-check-failed` 标签
4. 判定**非成功任务**：`status` 既不在成功集合（`COMPLETED`/`SUCCEEDED`/`SUCCESS`）也不在中性集合（`SKIPPED`/`IGNORED`）的 Job，均视为非成功——含 `FAILED`/`FAILURE`/`INIT`（下游未启动）/`CANCELED`/`RUNNING` 等
5. 存在非成功任务 → 打 `ci-pipeline-failed`；全部为成功或中性（SKIPPED/IGNORED）→ 打 `ci-pipeline-passed`
6. `api-check` 任务成功且日志级别为 `warn` → 打 `api-check-failed`；为 `info` → 打 `api-check-pass`；`error`、日志缺失或任务未成功时不打 API 标签

> 注意：`INIT`（下游因前置失败未启动）与 `CANCELED` 也算非成功，有任一即打 `ci-pipeline-failed`；仅 `SKIPPED`/`IGNORED` 不影响 `passed` 判定。

**例外（v1.3.0）**：判定为 `preblocked`（仅 `PreBuild_pipeline` 失败）时**跳过打标签**——不写 `ci-pipeline-failed` 也不写 `ci-pipeline-passed`，保留 PR 最近一次合法触发终态（issue#534：无权限用户评论 `/compile` 不应重置已通过的 CI 门禁标签）。

**API 检查标签（v1.4.0）**：`api-check` 在日志中输出 `API_CHECK_LEVEL=warn|info|error`。`query-pipeline` 仅在该任务成功时读取日志并添加 `api-check-failed` 或 `api-check-pass`；任务失败、跳过或日志不可用时保持无 API 标签，避免误报。

> `api-check-pass`、`api-check-failed` 需要提前在目标仓库创建。

**写结果标签前校验（v1.4.0, issue#19）**：防止"旧代码 run 覆盖新 run 门禁状态"（如触发后 PR 推新提交，旧 run 的 Test_finish 把 `ci-pipeline-passed` 写回，或用旧代码结果代表 MR 当前状态）。写标签前两道校验，任一不通过即不写结果标签并移除残留 `ci-pipeline-running`：

1. **sha 一致性**：workflow 传入本次 run 触发时的 PR head（`atomgit.event.pull_request.head.sha`，经 `trigger_head_sha` 入参），与 PR 当前 `head.sha`（API 实时查询）比对。不一致（触发后 PR 推了新提交）→ 本次 run 结果不代表 MR 当前代码，**不写 passed/failed**；`trigger_head_sha` 未获取到时告警跳过本校验。
2. **最新 run 校验**：本 run 非该 PR 最新触发（按 `run_number` 排序，非 start_time）时**不写结果标签**，由最新 run 接管门禁状态（避免两 run 并发收尾互相覆盖）。

> 校验在 `apply_label` 写标签前执行；`preblocked` 跳过逻辑优先级更高；任一校验不通过都会移除本 run 可能残留的 `ci-pipeline-running`。

## 使用示例

```yaml
- name: query-pipeline
  uses: cann/.gitcode/actions/query-pipeline@master
  with:
    owner: ${{ env.org_name }}
    repo: ${{ env.repo_name }}
    run_id: ${{atomgit.workflow_run_id}}
    token: ${{ secrets.GIT_TOKEN }}
    pr_number: ${{ env.MERGE_ID }}
    apply_label: 'true'
    trigger_head_sha: ${{ atomgit.event.pull_request.head.sha }}
```
