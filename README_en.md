# CANN Project Issue and PR Templates

English | [简体中文](./README.md)

This repository provides standardized Issue and Pull Request templates tailored for CANN projects, along with reusable [Actions](actions/README.md) for GitCode CI pipelines.

## Directory Structure

```text
.gitcode/
├── ISSUE_TEMPLATE/
│   ├── bug-report.yml        # Bug report template
│   ├── feature-request.yml   # Feature request template
│   ├── experience-request.yml # Experience request template
│   ├── question.yml          # Question template
│   ├── documentation.yml     # Documentation feedback template
│   ├── help-wanted.yml       # Help wanted task template
│   └── config.yml            # Template configuration
├── PULL_REQUEST_TEMPLATE.zh-CN.md  # PR template (Chinese)
├── PULL_REQUEST_TEMPLATE.md        # PR template (English)
└── workflows/                      # CI workflows for this repository

actions/                              # Reusable CI Actions; see actions/README.md for details
```

## CANN Standard Features

### 1. Standardized Environment Information

The bug report template prompts for complete Ascend environment details:

- Ascend hardware models (such as Ascend 910B/310P)
- CANN version

### 2. Feature Classification Taxonomy

Feature categories tailored to the Ascend AI ecosystem:

- Operator functionality
- Communication functionality
- Graph compilation
- Model conversion
- Performance
- Stability

### 3. Testing Specifications

Testing requirements for CANN projects:

- Unit testing
- Integration testing
- Smoke testing
- Operator generalization testing
- Performance testing
- Compatibility testing

### 4. Usage

1. Copy the `.gitcode` directory to the root directory of the target project to reuse the Issue/PR templates
2. Update the links in `config.yml` according to the target project
3. Add project-specific options to individual templates as needed

For input parameters and usage of pipeline Actions, refer to the [Actions Documentation](actions/README.md); the template copy step above does not include `actions/` in the repository root directory.

## References

- [Official CANN Documentation](https://www.hiascend.com/cann/document)
- [Ascend Community Forum](https://www.hiascend.com/forum/forum-0106101385921175004-1.html)
