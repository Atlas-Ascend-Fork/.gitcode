# api-check

依据 `mode` 参数执行不同流程：

- `mode: compile`：调用 `api_compile_upload.sh`，执行 API 文档生成、上报与可用性检查。
- `mode: check`：调用 `api_check.sh`，查询 PR 接口校验结果。可根据 `data.level` 更新
  `api-check-failed` / `api-check-success` 标签，并通过 `ATOMGIT_OUTPUT` 输出校验结果。

## check 模式行为

| 有效级别 | 任务结果 | PR 标签 |
| --- | --- | --- |
| `error` | 失败 | 清除 `api-check-success`、`api-check-failed` |
| `warn` | 成功 | 清除旧标签后添加 `api-check-failed` |
| `info` | 成功 | 清除旧标签后添加 `api-check-success` |

说明：

- “有效级别”会考虑 `api_check.sh` 中的确定性违例拦截逻辑，例如包内/包间重复头文件、
  废弃接口调用即使服务端返回 `warn`，仍会按 `error` 处理。
- 缺少 `data` 或 `data.level` 时保持任务成功，但不添加成功标签，避免误报。
- 标签更新失败只打印 WARNING，不改变 check 任务本身的成功/失败结果。
- `api-check-success`、`api-check-failed` 需要提前在仓库中创建。

## 输入参数

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `org_name` | 是 | 组织名称 |
| `mode` | 是 | 执行模式：`compile`（API文档生成上报）或 `check`（PR接口校验） |
| `repo_name` | 否 | 仓库名称 |
| `merge_id` | 否 | PR/MERGE 编号 |
| `workspace` | 否 | 代码工作目录（compile 模式必填） |
| `source_branch` | 否 | PR 源分支（compile 模式必填） |
| `target_branch` | 否 | PR 目标分支（compile 模式必填） |
| `token` | 否 | GitCode 个人访问令牌，check 模式需要更新标签时必填 |
| `apply_label` | 否 | 是否更新 `api-check-*` 标签，默认 `false` |

## 输出参数

| 参数 | 说明 |
| --- | --- |
| `level` | 有效级别，已考虑确定性违例拦截：`error` / `warn` / `info` |
| `data_level` | 服务端原始 `data.level`，缺失时为空 |
| `status` | 校验结果：`pass` / `fail` |
| `label` | 应添加的标签：`api-check-failed` / `api-check-success`，无需添加时为空 |

## 使用示例

compile 模式：

```yaml
- name: Checkout
  identifier: process_checkout
  uses: checkout
  with:
    ref: ${{ atomgit.event.pull_request.merge_commit_sha || atomgit.sha }}
    token: ${{ secrets.GIT_TOKEN }}
- name: api-check
  identifier: api-check
  uses: cann/.gitcode/actions/api-check@master
  with:
    org_name: ${{ env.org_name }}
    mode: compile
    repo_name: ${{ env.repo_name }}
    merge_id: ${{ env.MERGE_ID }}
    workspace: ${{ steps.process_checkout.outputs.path }}
    source_branch: ${{ env.SOURCE_BRANCH }}
    target_branch: ${{ env.TARGET_BRANCH }}
```

check 模式：

```yaml
- name: api-check
  uses: cann/.gitcode/actions/api-check@master
  with:
    org_name: ${{ env.org_name }}
    mode: check
    repo_name: ${{ env.repo_name }}
    merge_id: ${{ env.MERGE_ID }}
    token: ${{ secrets.GIT_TOKEN }}
    apply_label: ${{ vars.APPLY_LABEL }}
```
