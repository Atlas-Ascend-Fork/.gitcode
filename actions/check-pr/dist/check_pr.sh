#!/bin/bash
########
# Init #
########

#get params
source ${SCRIPT_DIR}/assert.sh
cat ${WORKSPACE}/pr_filelist.txt

LOG_HEAD "Build check PR changes"
cd ${SCRIPT_DIR} || exit

LOG_HEAD "check binary files"
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8

# 解码文件列表：跳过 .md 与不存在的文件，收集待检文件后批量识别类型，
# 避免逐文件 spawn file 进程（decoded_line 需先赋值再使用）
decoded_list="${WORKSPACE}/.pr_filelist_decoded.txt"
: > "${decoded_list}"
binary_check_result=0
while IFS= read -r line; do
    line=${line%$'\r'}
    decoded_line=$(printf '%b' "$line")
    if [[ "$decoded_line" == *.md ]]; then
        continue
    fi
    full_path="${WORKSPACE}/${decoded_line}"
    if [ ! -f "$full_path" ]; then
        echo "Checking: $full_path"
        echo "Warning: File not found: $full_path"
        continue
    fi
    printf '%s\n' "$full_path" >> "${decoded_list}"
done < "${WORKSPACE}/pr_filelist.txt"

if [ -s "${decoded_list}" ]; then
    # 批量执行 file（单进程多文件），按 "path: type" 输出逐行判定
    xargs -d '\n' file < "${decoded_list}" > "${decoded_list}.types" 2>/dev/null
    while IFS= read -r type_line; do
        full_path="${type_line%%:*}"
        file_type="${type_line#*: }"
        decoded_line="${full_path#${WORKSPACE}/}"
        if [[ "$decoded_line" =~ \.gitkeep$ ]]; then
            echo "Skipping .gitkeep: $decoded_line"
            continue
        fi
        if [[ "${REPOSITORY_NAME}" == "cann-recipes-serving" ]] && \
           [[ "$decoded_line" == "__init__.py" || "$decoded_line" == */__init__.py ]] && \
           [[ "$file_type" =~ ^[[:space:]]*empty[[:space:]]*$ ]]; then
            echo "Skipping empty __init__.py: $decoded_line"
            continue
        fi
        if [[ "${REPOSITORY_NAME}" != "cann-samples" ]] && \
           [[ "${REPOSITORY_NAME}" != "cann-learning-hub" ]] && \
           [[ "${REPOSITORY_NAME}" != "cann-recipes-docs" ]]; then
            # 非样例仓：命中文本类型白名单放行；否则仅允许白名单路径下的图片
            if ! echo "$file_type" | grep -qiE 'text|json|svg|ascii|utf|unicode|xml|csv|ini'; then
                if [[ "${REPOSITORY_NAME}" == "cannbot" ]]; then
                    # cannbot 仓库：放通 docs/ 和 dsh/ 下的 png/jpg/ico
                    if ! [[ "$decoded_line" =~ ^(docs?|dsh)/([^/]*/)*[^/]*\.(png|jpg|ico|PNG|JPG|ICO)$ ]]; then
                        LOG_ERROR "Binary file not allowed in cannbot path: $decoded_line"
                        binary_check_result=1
                    fi
                elif [[ "${REPOSITORY_NAME}" == "cann-recipes-serving" ]]; then
                    # cann-recipes-serving 仓库：放通任意层级的 doc(s)/ 和 images/ 下的 png/jpg/jpeg
                    if ! [[ "$decoded_line" =~ (^|/)(docs?|images)/([^/]*/)*[^/]*\.(png|jpg|jpeg|PNG|JPG|JPEG)$ ]]; then
                        LOG_ERROR "Binary file not allowed in cann-recipes-serving path: $decoded_line"
                        binary_check_result=1
                    fi
                else
                    # 其他普通仓库：只放通 docs/ 下的 png/jpg（保持原逻辑）
                    if ! [[ "$decoded_line" =~ ^docs?/([^/]*/)*[^/]*\.(png|jpg|PNG|JPG)$ ]]; then
                        LOG_ERROR "Binary file not allowed in this path: $decoded_line"
                        binary_check_result=1
                    fi
                fi
            fi
        else
            # cann-samples/cann-learning-hub/cann-recipes-docs：只允许图片文件放在 images 目录，任意层级
            if ! echo "$file_type" | grep -qi 'text\|json\|svg'; then
                if [[ ! "$decoded_line" =~ ^images/ && ! "$decoded_line" =~ /images/ ]]; then
                    LOG_ERROR "Binary file must be placed under images directory in ${REPOSITORY_NAME}: $decoded_line"
                    binary_check_result=1
                fi
            fi
        fi
    done < "${decoded_list}.types"
fi
rm -f "${decoded_list}" "${decoded_list}.types"
DP_ASSERT_EQUAL "${binary_check_result}" "0" "check binary files"

python3 ${SCRIPT_DIR}/check_empty_file.py ${WORKSPACE} ${WORKSPACE}/pr_filelist.txt "${REPOSITORY_NAME}"
DP_ASSERT_EQUAL "$?" "0" "check empty file"

# md 双语检查分两组生效：
# - 常规名单仓：除两个 feature 分支外，全分支生效
# - ops-ras/ops-cv/opbase/ops-math/ops-nn/ops-transformer：仅在 master 分支生效
run_md_check=false
if [[ "${REPOSITORY_NAME}" == @(metadef|driver|driver-dev|amct|asc-devkit|pypto|ge|oam-tools|runtime|graph-autofusion|hixl|tensorflow|hcomm|hccl|asc-tools|asc-comm|) ]] && \
   [ "${GIT_TARGET_BRANCH}" != "feature/community-tasks" ] && \
   [ "${GIT_TARGET_BRANCH}" != "feature/tensor_api_from_9.0.0" ];then
    run_md_check=true
elif [[ "${REPOSITORY_NAME}" == @(ops-ras|triton-inference-server-ge-backend|xla-npu|ops-cv|opbase|ops-nn|ops-transformer|ops-math|shmem|sip|ascend-boost-comm|ascend-transformer-boost|ops-collections|ops-gnn|catcos|ops-fft|ops-sparse|ops-blas|cmake|cannbot-dsl|manifest|cann-spack-package|gauss-splat|atvoss|cann-recipes-harmony-infer|npu-simulator|ops-rand|cann-recipes-docs|cann-bench) ]] && \
   [ "${GIT_TARGET_BRANCH}" == "master" ];then
    run_md_check=true
fi

if [ "${run_md_check}" = "true" ];then
    echo "check md files"
    python3  ${SCRIPT_DIR}/check_md_files.py ${REPOSITORY_NAME} ${GIT_TARGET_BRANCH} ${SCRIPT_DIR}/repo_md_files.yaml ${WORKSPACE}/pr_filelist_mod.txt ${WORKSPACE}
    md_check_rc=$?
    if [ "${md_check_rc}" != "0" ];then
        # 双语翻译问题不再拦截流水线
        LOG_ERROR "Check ${REPOSITORY_NAME} md files is failed. (bilingual issues found, commenting on PR instead of blocking)"
        MD_RESULT_FILE="${WORKSPACE}/md_bilingual_check_result.json"
        MD_PR_NUMBER="${MERGE_ID:-${PR_NUMBER:-}}"
        if [ -s "${MD_RESULT_FILE}" ] && [ -n "${MD_PR_NUMBER}" ];then
            PR_OWNER=$(git -C ${WORKSPACE} remote get-url origin | sed -E 's#.*gitcode\.com[/:]([^/]+)/.*#\1#')
            python3 ${SCRIPT_DIR}/post_pr_file_comments.py "${PR_OWNER}" "${REPOSITORY_NAME}" "${MD_PR_NUMBER}" "${MD_RESULT_FILE}"
            if [ "$?" != "0" ];then
                LOG_ERROR "post md bilingual file comments failed, continue (non-blocking)"
            fi
        else
            LOG_ERROR "no result file(${MD_RESULT_FILE}) or PR number(${MD_PR_NUMBER}), skip commenting, continue (non-blocking)"
        fi
    else
        LOG_INFO "Check ${REPOSITORY_NAME} md files is success."
    fi
fi

# OSS 开源依赖门禁：对 oss-dep/<repo_name>_oss_dep_security_gate.json 受控的
# ops & toolkits 业务仓开启（名单与 oss-dep/ 门禁文件保持一致）；其中仅
# asc-devkit/ops-math 实际拦截，其余仓执行门禁检测与日志上传但不拦截
# （见 check_oss_dep.py）
if [[ "${REPOSITORY_NAME}" == @(ops-cv|ops-math|ops-nn|ops-ras|ops-transformer|dvpp-dev|hixl|amct|pto-as|opbase|runtime|atvc|asc-tools|asc-devkit|metadef|ge|graph-autofusion|pto-isa|pypto|acl-extend-dev|oam-tools|hcomm|hccl|cannbot-dsl-dev) ]]; then
    LOG_HEAD "Check URL and third-party library gate"
    python3 ${SCRIPT_DIR}/check_oss_dep.py ${WORKSPACE} ${REPOSITORY_NAME} ${GIT_TARGET_BRANCH} "${MERGE_ID:-}"
    DP_ASSERT_EQUAL "$?" "0" "check URL and third-party library gate"
else
    LOG_HEAD "oss dep gate not enabled for ${REPOSITORY_NAME}, skip"
fi

# PR 关联 issue 门禁：仓库配置变量 PR_ISSUE 为 true 时生效，未配置或 false 跳过
if [ "${PR_ISSUE}" = "true" ]; then
    LOG_HEAD "Check PR linked issues"
    PR_OWNER=$(git -C ${WORKSPACE} remote get-url origin | sed -E 's#.*gitcode\.com[/:]([^/]+)/.*#\1#')
    echo "PR owner: ${PR_OWNER}"
    python3 ${SCRIPT_DIR}/check_pr_linked_issue.py "${MERGE_ID:-}" "${PR_OWNER}"
    DP_ASSERT_EQUAL "$?" "0" "Check ${REPOSITORY_NAME} PR(${MERGE_ID:-}) linked issues"
else
    LOG_HEAD "check linked issue not enabled for ${REPOSITORY_NAME} (PR_ISSUE=${PR_ISSUE:-unset}), skip"
fi

# SIMT C++ API 门禁：仓库配置变量 PR_SIMT_CPP_API_CHECK 为 true 时生效
if [ "${PR_SIMT_CPP_API_CHECK}" = "true" ]; then
    LOG_HEAD "Check newly added SIMT C++ API usage"
    python3 ${SCRIPT_DIR}/check_simt_cpp_api.py ${WORKSPACE} ${REPOSITORY_NAME} ${GIT_TARGET_BRANCH}
    DP_ASSERT_EQUAL "$?" "0" "Check ${REPOSITORY_NAME} newly added SIMT C++ API usage"
else
    LOG_HEAD "SIMT C++ API check not enabled for ${REPOSITORY_NAME} (PR_SIMT_CPP_API_CHECK=${PR_SIMT_CPP_API_CHECK:-unset}), skip"
fi

if [[ "${REPOSITORY_NAME}" == @(opbase|ops-nn|ops-cv|ops-math|ops-ras|ops-transformer|cannbot-skills|runtime|hixl|oam-tools|cannbot-sentry) ]];then
    LOG_HEAD "**Review the PR for any secrets leak**"
    bash ${SCRIPT_DIR}/pr_secret_scan.sh "${REPOSITORY_NAME}" "${MERGE_ID:-${PR_NUMBER:-}}"
fi
