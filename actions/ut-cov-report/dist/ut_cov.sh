#!/bin/bash

GIT_TOKEN="${GIT_TOKEN:-}"
cd "${WORKSPACE}"
UT_COV_EXIT=0

# 先拿到原始远程地址
ORIG_URL=$(git remote get-url origin)
echo ${ORIG_URL}

# 配置远端分支映射规则
git config --local remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"

# if [[ -n "${GIT_TOKEN}" ]]; then
#   AUTH_URL=$(echo "$ORIG_URL" | sed "s|https://|https://cann-robot:${GIT_TOKEN}@|")
#   git fetch "${AUTH_URL}" "+refs/heads/*:refs/remotes/origin/*" --unshallow
# else
#   echo "未传入GIT_TOKEN，直接拉取公开仓库"
#   git fetch origin "+refs/heads/*:refs/remotes/origin/*" --unshallow
# fi

if [[ -n "${GIT_TOKEN}" ]]; then
  AUTH_URL=$(echo "$ORIG_URL" | sed "s|https://|https://cann-robot:${GIT_TOKEN}@|")
  git fetch "${AUTH_URL}" "${TARGET_BRANCH}:refs/remotes/origin/${TARGET_BRANCH}" --unshallow
else
  echo "公开仓库，无Token直接拉取"
  git fetch origin "${TARGET_BRANCH}" --unshallow
fi

if [ "${COV_MODE}" = "report" ];then
    cd "${SCRIPT_DIR}/ut"
    chmod +x ./addlcov
    if [ "${UT_FIELD}" = "ops-transformer" ];then
        python3 ${WORKSPACE}/cmake/scripts/convert_yaml.py ${WORKSPACE}/tests/test_config.yaml
        yaml_path="${WORKSPACE}/tests/test_config.yaml"
    else
        yaml_path="${WORKSPACE}/classify_rule.yaml"
    fi
    python3 count_files.py "${yaml_path}" "${UT_FIELD}" "${WORKSPACE}" "${WORKSPACE}"
    bash generate_ut_report.sh || UT_COV_EXIT=1
else
    echo "${UT_PROCESS}"
    if [ "${UT_PROCESS}" = "ut_cov" ];then
      cd "${SCRIPT_DIR}/ut"
      chmod +x ./addlcov
      if [ "${LANGUAGE}" != "ts" ];then
          python3 count_files.py "${WORKSPACE}/classify_rule.yaml" "${UT_TYPE}" "${WORKSPACE}" "${WORKSPACE}"
      fi
      if [ "${LANGUAGE}" = "cpp" ];then
          coverage_info="${WORKSPACE}/cov/coverage.info"
          inc_out_dir=""
          if [ ! -f "${coverage_info}" ]; then
              coverage_info=$(find "${WORKSPACE}" -type f -name "coverage.info" -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -n1 | sed 's/^[^ ]* //')
              [ -n "${coverage_info}" ] && inc_out_dir="$(dirname "${coverage_info}")/inc_cov"
          fi
          if [ -z "${coverage_info}" ]; then
              echo "ERROR: 未找到 coverage.info(固定路径与全仓查找均未命中), 覆盖率门禁未执行, 判定为失败"
              UT_COV_EXIT=1
          else
              echo "[INFO] 使用覆盖率 info: ${coverage_info}"
              bash generate_ut_cov.sh "${UT_TYPE}" "${TARGET_BRANCH}" "${WORKSPACE}" True "${coverage_info}" "${COVERAGE_NUM}" "${WORKSPACE}/pr_filelist_mod.txt" "" "${inc_out_dir}" || UT_COV_EXIT=1
          fi
          if [ -n "${coverage_info}" ]; then
              coverage_path=$(dirname "${coverage_info}")
          else
              coverage_path=$(find "${WORKSPACE}" -name "cov" | head -n1)
          fi
          if [ -d "${coverage_path}" ]; then
              cd "${coverage_path}"
              tar -zcf ut_cov_${UT_TYPE}.tar.gz *
              cp -rf ut_cov_${UT_TYPE}.tar.gz "${WORKSPACE}"
          else
              echo "ERROR: 未找到覆盖率产出目录, 跳过打包 ut_cov_${UT_TYPE}.tar.gz"
          fi
      elif [ "${LANGUAGE}" = "python" ];then
          bash generate_ut_cov_python.sh || UT_COV_EXIT=1
      elif [ "${LANGUAGE}" = "ts" ];then
          bash generate_ut_cov_ts.sh || UT_COV_EXIT=1
      fi
    elif [ "${UT_PROCESS}" = "coverage" ];then
      cd "${WORKSPACE}"
      # 打印环境变量，确认工作目录
      echo "DEBUG WORKSPACE: [${WORKSPACE}]"
      echo "DEBUG UT_TYPE: [${UT_TYPE}]"

      # 查找 ops.info
      coverage_info=$(find "${WORKSPACE}" -type f -name "ops.info" | head -n1)
      echo "DEBUG 第一轮find ops.info: [${coverage_info}]"

      # 为空则查 coverage.info
      if [[ -z "${coverage_info}" ]]; then
          coverage_info=$(find "${WORKSPACE}" -type f -name "coverage.info" | head -n1)
          echo "DEBUG 第二轮find coverage.info: [${coverage_info}]"
      fi

      # 双重校验：变量非空 + 文件真实存在
      if [[ -z "${coverage_info}" ]]; then
          echo "ERROR: 未找到 ops.info / coverage.info 任意文件"
          exit 0
      fi
      if [[ ! -f "${coverage_info}" ]]; then
          echo "ERROR: 找到的路径不存在文件: ${coverage_info}"
          ls -la "${WORKSPACE}"
          exit 0
      fi

      # 拷贝、重命名，所有变量加双引号兼容空格路径
      cp -f "${coverage_info}" ./coverage.info
      mv ./coverage.info "./coverage_${UT_TYPE}.info"
    fi
fi

# UT/覆盖率失败软失败: 当前仓名在 UT_SOFT_FAIL_REPOS 清单(空格分隔)内时不拦截
# 仓名取 WORKSPACE 末段, 与 get_ai_inc_cov.py 的 component_name 逻辑一致
# 清单默认取 .gitcode 仓内置配置 dist/ut_soft_fail_repos.txt, 调用方显式传参时优先
if [ -z "${UT_SOFT_FAIL_REPOS:-}" ] && [ -f "${SCRIPT_DIR}/ut_soft_fail_repos.txt" ]; then
    UT_SOFT_FAIL_REPOS=$(sed '/^[[:space:]]*#/d' "${SCRIPT_DIR}/ut_soft_fail_repos.txt" | tr '\n' ' ')
fi
repo_name=$(basename "${WORKSPACE}")
if [ "${UT_COV_EXIT}" -ne 0 ]; then
    case " ${UT_SOFT_FAIL_REPOS:-} " in
        *" ${repo_name} "*)
            echo "[ut_soft_fail] ${repo_name} 在 UT_SOFT_FAIL_REPOS 清单内, UT/覆盖率失败不拦截"
            UT_COV_EXIT=0
            ;;
        *)
            echo "[ut_hard_fail] ${repo_name} 不在 UT_SOFT_FAIL_REPOS 清单内, UT/覆盖率失败拦截"
            ;;
    esac
fi
exit "${UT_COV_EXIT}"
