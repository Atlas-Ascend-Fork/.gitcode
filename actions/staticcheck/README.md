# staticcheck

按 `check_type` 分发到对应静态检查工具：

- `md_check`：调用 `docs-ci/docs-ci.sh` 进行 Markdown 文档规范检查（支持 markdownlint / tag_closed / link_validity / resource_existence / codespell / compliance 等子工具）。
- 其他取值：不执行任何检查（见下方告警，避免静默跳过）。

> ⚠️ 仅 `md_check` 会触发 `docs-ci.py` 的 Markdown 检查（`tool_name != 'md_check'` 直接 exit 0，不执行检查）。旧文档中的 `markdown` 已废弃，请迁移为 `md_check`；使用其他取值流水线会静默"成功"，检查未执行。

## 输入参数

| 参数 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `workspace` | 是 | - | 代码工作目录 |
| `check_type` | 是 | - | 检查类型，如 `md_check` |
| `repo_name` | 是 | - | 仓库名称 |
| `target_branch` | 是 | - | 对比基准分支 |
| `merge_id` | 是 | - | PR/MERGE 编号 |
| `commit_id` | 否 | `0` | 当前提交 commit hash |

## 使用示例

```yaml
- name: Checkout
  identifier: process_checkout
  uses: checkout
  with:
    ref: ${{ atomgit.event.pull_request.merge_commit_sha || atomgit.sha }}
    token: ${{ secrets.GIT_TOKEN }}
- name: staticcheck
  identifier: staticcheck
  uses: cann/.gitcode/actions/staticcheck@master
  with:
    check_type: md_check
    target_branch: ${{ env.TARGET_BRANCH }}
    repo_name: ${{ env.repo_name }}
    merge_id: ${{ env.MERGE_ID }}
    commit_id: ${{ env.COMMIT_ID }}
    workspace: ${{ steps.process_checkout.outputs.path }}
```
