"""scripts 下检查脚本的纯逻辑测试: 仓库类型判定 / PR URL 拼接
(三个脚本 anti_virus/codecheck/codescan 的 CodeCheck 类同构, 此处覆盖 anti_virus)"""
import anti_virus_gitcode as anti


def _make(gitxx_api, repo_type=None):
    obj = anti.CodeCheck(
        access_key="ak", secret_access_key="sk",
        access_key_get="ak2", secret_access_key_get="sk2",
        org_name="CANN", repository_name="ops-nn", pr_id="123", commit_id="abc",
        gitxx_api=gitxx_api,
    )
    if repo_type:
        obj.repo_type = repo_type
    return obj


def test_determine_repo_type_gitcode():
    obj = _make("https://api.gitcode.com/api/v5/repos")
    assert obj._determine_repo_type() == "gitcode"


def test_determine_repo_type_gitee():
    obj = _make("https://gitee.com/api/v5/repos")
    assert obj._determine_repo_type() == "gitee"


def test_determine_repo_type_unknown():
    obj = _make("https://unknown.example/api")
    assert obj._determine_repo_type() is None


def test_get_pr_url_gitcode():
    obj = _make("https://api.gitcode.com/api/v5/repos")
    obj.repo_type = "gitcode"
    obj._get_pr_url()
    assert obj.pr_url == "https://gitcode.com/CANN/ops-nn/pull/123"


def test_get_pr_url_gitee():
    obj = _make("https://gitee.com/api/v5/repos")
    obj.repo_type = "gitee"
    obj._get_pr_url()
    assert "/CANN/ops-nn/pulls/123" in obj.pr_url
