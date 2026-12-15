# check-pr

对 `get-pr` 产出的变更文件进行基础合规检查：

1. 二进制/图片文件路径校验：默认仅允许 `docs*/.../*.png|*.jpg` 路径下提交图片（`cann-recipes-serving` 仓放通任意层级 `doc(s)/images/` 下的 `png/jpg/jpeg` 并豁免 0 字节空 `__init__.py`），其余二进制文件报错（文件列表解码后经 `xargs file` 批量识别，跳过 `.md` 与不存在文件）。
2. Markdown 链接检查：调用 `check_markdown_links.py` 校验 HTTP 链接、相对路径、锚点、图片、邮箱是否有效（支持并发重试）。
3. **OSS 开源依赖门禁（暂仅在 asc-devkit / ops-math 仓实际拦截，其余受控仓观察模式）**：调用 `check_oss_dep.py`，检测 PR 新增内容（`update_file_detail.txt`）中的 URL 链接、C 三方库引用（`add_cann_third_party(xxx)`）与 Python/NodeJS 依赖声明是否合规。门禁基线按仓拆分：
   - 各仓门禁文件 `oss-dep/<repo_name>_oss_dep_security_gate.json`（仓名 + 后缀，文件内以分支名为 key，暂仅登记 `master`，由 sbom 扫描工程按仓生成）；
   - 公共白名单 `oss-dep/oss_dep_security_gate_common.json`（`url` 字段，公共前缀/完整网址，各受控仓统一叠加生效）；
   - 放行：命中上述白名单，或 URL 识别为依赖组件制品且版本满足 `opensource_py` / `opensource_js` 约束；豁免路径（`doc(s)/`、`__pycache__/`、`node_modules/`、`.git/`、`.md`、图片文件、LFS 指针）不参与检测；
   - 拦截：URL / 三方库 / 依赖组件不在白名单内或版本超出约束（版本超出时在 `requirements.txt` / `package.json` 同步声明该版本可放行）。
   完整判定逻辑见 `dist/check_oss_dep.py` 模块说明；日志留档与结果展示见第 4、5 点。
4. **门禁日志留档**：常规放行（白名单/版本范围内等）聚合统计输出，避免大 PR 逐条日志刷屏；同步更新放行、豁免与拦截逐条输出。触发门禁豁免（豁免路径/图片文件/LFS 指针）或门禁拦截时，全量检查日志（含仓库/分支/PR编号/结论/豁免路径/明细）写入 workspace 下 `oss-dep-gate-log/<yyyymmdd>/oss-dep-gate-check_<仓名>_<分支>_<PR号>.txt`，由流水线 `obs-upload` 步骤（`if: always()`）统一上传至 OBS `CANN/oss_dep_check/` 前缀（按日期分档，全仓聚合），供后续追溯使用；正常放行（无豁免）不产生日志文件。
5. **门禁结果展示（受控仓执行检查后生效，展示效果对齐 SCA 官方任务面板）**：生成"OSS 开源依赖门禁" Markdown 面板（结论 / 分类放行拦截统计 / 拦截明细表），追加到步骤摘要（`$ATOMGIT_STEP_SUMMARY`），支持时在流水线 run 页 Summary 区渲染面板；环境变量缺失时静默跳过。展示通道异常仅告警，不影响门禁结论与退出码。
6. **PR 泄密扫描**：调用 `pr_secret_scan.sh`（参照 aicodecheck.sh 修改），入参仅 5 个——`repository`（`repo_name`）、`pr_id`（优先 CI `MERGE_ID`，回退 `pr_number` 入参）、`agent_hub_url`、`AGENT_HUB_TOKEN`、`gitcode_token`（`git_token`，预留）；触发 agent-hub `pr-secret-review` skill 泄密检视后即返回（agent 异步执行，不阻塞流水线），检视结果由 agent 以行内评论发表在 PR 上（不重复评论）；触发失败（HTTP 非 2xx）将导致本步骤失败。
 7. **SIMT C++ API 门禁（按仓库开关启用）**：仓库变量 `PR_SIMT_CPP_API_CHECK=true` 时，解析 `update_file_detail.txt` 中的 PR 新增行；`.cc/.cpp/.h/.hpp/.inc/.inl` 文件新增使用 `Simt::xxx` 且 API 不在白名单时拦截，并提示改用 SIMT C API。当前白名单仅包括 `UintDiv`，其余 `Simt::` 命名空间 API 均拦截；新增 `using namespace Simt;` 或 `using namespace AscendC::Simt;` 也会拦截。检查时在内存中屏蔽 C/C++ 注释和字符串字面量，只识别真实代码使用，不修改源码文件；源文件读取失败时回退检查原始新增行。若无法获取 PR patch，打 warning 后跳过检查。

## 输入参数

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `workspace` | 是 | 代码检出目录 |
| `repo_name` | 是 | 仓库名称（部分仓库跳过 Markdown 链接检查；URL/三方库门禁以仓库名作为门禁文件 key；泄密扫描作为 repository 入参） |
| `target_branch` | 否 | 目标分支，默认 `master`，作为仓名门禁文件 `oss-dep/<repo_name>_oss_dep_security_gate.json` 内的分支 key 决定是否触发门禁 |
| `pr_number` | 否 | PR 编号（泄密扫描、OSS 门禁日志文件名等使用） |
| `git_token` | 否 | gitcode_token，GitCode API token（PR 关联 issue 检测、泄密扫描 PR 打标签、md 双语检查文件评论） |
| `pr_issue` | 否 | 仓库配置变量，为 true 时开启 PR 关联 issue 检测，未配置或 false 跳过 |
| `agent_hub_token` | 否 | agent-hub 认证 token，触发 AI 泄密扫描用（仅泄密扫描启用的仓需要） |
| `agent_hub_url` | 否 | agent-hub 服务地址，默认 `https://cannbot.hicann.cn/agent-hub` |
| `pr_simt_cpp_api_check` | 否 | 仓库配置变量，为 `true` 时开启 SIMT C++ API 新增使用拦截，未配置或 `false` 跳过 |

## 产物

| 文件 | 说明 |
| --- | --- |
| `link_check_report.txt` | 失败链接报告 |
| `link_details.csv` | 全部链接检查明细 |

## 脚本执行行为

`check_pr.sh` 通过 Node.js 子进程流式转发 stdout/stderr，输出大小不会触发 `execFile` 的默认缓冲区上限；UTF-8 字符跨数据块时会保持完整。脚本运行超过 10 分钟将收到 SIGTERM，且无论脚本如何处理该信号，action 都会以超时失败结束。

## 使用示例

```yaml
- name: Checkout
  identifier: process_checkout
  uses: checkout
  with:
    ref: ${{ atomgit.event.pull_request.merge_commit_sha || atomgit.sha }}
    token: ${{ secrets.GIT_TOKEN }}
- name: check-pr
  identifier: check-pr
  uses: cann/.gitcode/actions/check-pr@master
  with:
    repo_name: ${{ env.repo_name }}
    workspace: ${{ steps.process_checkout.outputs.path }}
    agent_hub_token: ${{ secrets.AGENT_HUB_TOKEN }}
    pr_simt_cpp_api_check: ${{ vars.PR_SIMT_CPP_API_CHECK }}
```
