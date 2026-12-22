# .gitcode 仓库测试

本仓库测试覆盖 **CI 门禁插件脚本的纯逻辑函数**（标签判定、权限准入、黑名单、依赖版本比对、SIMT API 检测、签名/哈希等）。

## 测试范围

| 模块 | 测试内容 |
| --- | --- |
| `query-pipeline` | 门禁标签判定（passed/failed/preblocked）、前置拦截识别（issue#534）、api-check 日志级别解析/API 标签、时间/URL 解析 |
| `pre-pipeline` | 触发者黑名单（大小写不敏感/逗号分隔）、权限校验（PR作者/push/维护者放通、read/非成员拦截）、API 标签清理 |
| `api-check` | 校验级别判定、`API_CHECK_LEVEL` 输出、步骤输出参数、确定性违例强制拦截 |
| `check-pr` | 三方依赖版本比对/豁免路径、SIMT C++ API 检测/注释遮蔽、Markdown 链接/锚点解析、双语文档配对 |
| `download-logs` | 日志 zip 解压、日志头部生成、文件名清理、时间/URL 解析 |
| `staticcheck` | diff 新增行解析、行号范围转换 |
| `ut-cov-report` | 分类规则列表格式转换、info 分批合并边界不丢文件、diff 状态码区分、子进程执行超时不被阻塞读取绕过、测试与示例源文件(tests、examples 目录)不进入增量覆盖率、改动文件缺覆盖率数据时退出码跟随拦截标记 |
| `scripts/apig_sdk` | SM3 国密哈希（标准向量）、apig 签名库（urlencode/URI/QueryString/headers） |
| `scripts` | 检查脚本仓库类型判定、PR URL 拼接 |

> 说明：GitCode API / OBS / 网络相关函数不做真实调用测试（由 CI 实际运行覆盖），本套用例只覆盖**确定性纯逻辑**。

## 运行方式

```bash
pip install -r tests/requirements.txt
python -m pytest tests/ -v
```

## 目录结构

tests 目录镜像仓库结构，测试放在与源码对应的路径下（`tests/<源码路径>`）：

```
tests/
├── README.md                          # 本文件
├── conftest.py                        # pytest 公共配置(自动加入各脚本 import 路径)
├── requirements.txt                   # 测试依赖
├── actions/
│   ├── query-pipeline/                # test_query_pipeline.py
│   ├── pre-pipeline/                  # test_pre_pipeline.py
│   ├── api-check/                     # test_api_check.py
│   ├── check-pr/                      # test_check_oss_dep / test_check_simt_cpp_api /
│   │                                  # test_check_markdown_links / test_check_md_files
│   ├── download-logs/                 # test_download_logs.py
│   ├── staticcheck/                   # test_sc_public_module.py
│   └── ut-cov-report/                 # test_get_classify_rule_content.py、test_get_ai_inc_cov.py、test_create_change_xml.py
└── scripts/
    ├── apig_sdk/                      # test_signer.py / test_sm3_hash.py
    └── test_check_scripts.py
```
