#!/usr/bin/env python3
"""Gate newly added non-whitelisted APIs under the Simt namespace."""

import os
import re
import subprocess
import sys
from collections import defaultdict


SOURCE_SUFFIXES = {".cc", ".cpp", ".h", ".hpp", ".inc", ".inl"}

SIMT_CPP_API_WHITELIST = {"UintDiv"}

SIMT_CPP_API_PATTERN = re.compile(
    r"(?<![\w:])(?:(?:::)?AscendC\s*::\s*)?Simt\s*::\s*"
    r"(?:template\s+)?([A-Za-z_]\w*)")
USING_SIMT_NAMESPACE_PATTERN = re.compile(
    r"\busing\s+namespace\s+(?:(?:::)?AscendC\s*::\s*)?Simt\s*;")
HUNK_PATTERN = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
RAW_STRING_PREFIX_PATTERN = re.compile(r'R"([^ ()\t\v\f\n]*)\(')


def log_info(message):
    print("[INFO] check_simt_cpp_api: {}".format(message))


def log_warning(message):
    print("[WARN] check_simt_cpp_api: {}".format(message))


def log_error(message):
    print("[ERROR] check_simt_cpp_api: {}".format(message))


def load_patch(workspace, target_branch):
    patch_file = os.path.join(workspace, "update_file_detail.txt")
    if os.path.isfile(patch_file):
        log_info("read code patch: {}".format(patch_file))
        with open(patch_file, "r", encoding="utf-8", errors="replace") as patch:
            return patch.read()

    log_warning("code patch file does not exist: {}, try git diff".format(patch_file))
    ref = "origin/{}".format(target_branch)
    try:
        check = subprocess.run(
            ["git", "-C", workspace, "rev-parse", "--verify", "--quiet", ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        if check.returncode != 0:
            log_warning("reference does not exist: {}".format(ref))
            return None

        result = subprocess.run(
            ["git", "-C", workspace, "diff", "-U0", "-w", "--no-renames",
             "{}...HEAD".format(ref)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=300,
        )
        if result.returncode != 0:
            log_warning("git diff failed: {}".format(
                result.stderr.decode("utf-8", errors="replace").strip()))
            return None
        return result.stdout.decode("utf-8", errors="replace")
    except Exception as error:
        log_warning("git diff failed: {}".format(error))
        return None


def is_source_file(path):
    return os.path.splitext(path)[1].lower() in SOURCE_SUFFIXES


def parse_added_lines(diff_text):
    added_lines = defaultdict(list)
    current_file = ""
    new_line = 0

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            if path.startswith("b/"):
                path = path[2:]
            current_file = path
            continue

        hunk = HUNK_PATTERN.match(line)
        if hunk:
            new_line = int(hunk.group(1))
            continue

        if line.startswith("+") and not line.startswith("+++"):
            content = line[1:]
            if current_file and is_source_file(current_file):
                added_lines[current_file].append((new_line, content))
            new_line += 1
        elif line.startswith(" "):
            new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            # Deleted lines do not advance line numbers in the new file.
            continue

    return added_lines


def mask_non_code(text):
    """Replace comments and literal contents with spaces in memory only."""
    output = []
    state = "code"
    raw_delimiter = ""
    i = 0
    while i < len(text):
        char = text[i]
        following = text[i + 1] if i + 1 < len(text) else ""

        if state == "code":
            if char == "/" and following == "/":
                output.extend((" ", " "))
                i += 2
                state = "line_comment"
                continue
            if char == "/" and following == "*":
                output.extend((" ", " "))
                i += 2
                state = "block_comment"
                continue
            if char == "R" or char == "r":
                prefix = RAW_STRING_PREFIX_PATTERN.match(text, i)
                if prefix:
                    output.extend(prefix.group(0))
                    i += len(prefix.group(0))
                    raw_delimiter = ")" + prefix.group(1) + '"'
                    state = "raw_string"
                    continue
            if char == '"' or char == "'":
                output.append(char)
                i += 1
                state = "string" if char == '"' else "char"
                continue
            output.append(char)
            i += 1
            continue

        if state in ("string", "char"):
            quote = '"' if state == "string" else "'"
            if char == "\\\\":
                output.extend((char, following))
                if following:
                    output[-1] = " " if following != "\n" else following
                i += 2
                continue
            if char == quote:
                output.append(char)
                i += 1
                state = "code"
                continue
            output.append(" " if char != "\n" else char)
            i += 1
            continue

        if state == "raw_string":
            end_candidate = text.find(raw_delimiter, max(i, 0))
            if end_candidate < 0:
                output.extend(" " if char != "\n" else char for char in text[i:])
                break
            output.extend(" " if char != "\n" else char for char in text[i:end_candidate])
            output.extend(raw_delimiter)
            i = end_candidate + len(raw_delimiter)
            state = "code"
            continue

        if state == "line_comment":
            if char == "\n":
                output.append(char)
                state = "code"
                i += 1
            else:
                output.append(" ")
                i += 1
            continue

        if state == "block_comment":
            if char == "*" and following == "/":
                output.extend((" ", " "))
                i += 2
                state = "code"
                continue
            output.append(" " if char != "\n" else char)
            i += 1
            continue

    return "".join(output)


def safe_source_path(workspace, relative_path):
    workspace_path = os.path.realpath(workspace)
    source_path = os.path.realpath(os.path.join(workspace_path, relative_path))
    if source_path != workspace_path and not source_path.startswith(
            workspace_path + os.sep):
        return None
    return source_path


def find_usages(workspace, file_path, line_contents):
    source_path = safe_source_path(workspace, file_path)
    source_lines = None
    if source_path and os.path.isfile(source_path):
        try:
            with open(source_path, "r", encoding="utf-8", errors="replace") as source:
                source_lines = mask_non_code(source.read()).splitlines()
        except OSError as error:
            log_warning("cannot read source file for masking, fallback to raw diff: "
                        "{}: {}".format(file_path, error))
    else:
        log_warning("source file not found for masking, fallback to raw diff: {}".format(
            file_path))

    whitelist_usages = []
    blocked_usages = []
    for line_no, raw_content in line_contents:
        if source_lines is not None and 0 < line_no <= len(source_lines):
            content = source_lines[line_no - 1]
        else:
            if source_lines is not None:
                log_warning("added line out of source range, fallback to raw diff: "
                            "{}:{}".format(file_path, line_no))
            # When the source file cannot be read or the diff line number is
            # misaligned, mask the raw diff line as well to avoid treating
            # comments and literals as real code.
            content = mask_non_code(raw_content)

        namespace_usage = USING_SIMT_NAMESPACE_PATTERN.search(content)
        if namespace_usage:
            blocked_usages.append(
                (file_path, line_no, namespace_usage.group(0)))

        for usage in SIMT_CPP_API_PATTERN.finditer(content):
            item = (file_path, line_no, usage.group(0))
            if usage.group(1) in SIMT_CPP_API_WHITELIST:
                whitelist_usages.append(item)
            else:
                blocked_usages.append(item)

    return whitelist_usages, blocked_usages


def main():
    if len(sys.argv) < 4:
        log_error("usage: check_simt_cpp_api.py <WORKSPACE> <REPOSITORY_NAME> "
                  "<GIT_TARGET_BRANCH>")
        return 2

    workspace = sys.argv[1]
    repo_name = sys.argv[2]
    target_branch = sys.argv[3] or "master"

    diff_text = load_patch(workspace, target_branch)
    if diff_text is None:
        log_warning("cannot get code patch, skip SIMT C++ API gate")
        return 0

    whitelist_usages = []
    blocked_usages = []
    for file_path, line_contents in parse_added_lines(diff_text).items():
        file_whitelist, file_blocked = find_usages(workspace, file_path, line_contents)
        whitelist_usages.extend(file_whitelist)
        blocked_usages.extend(file_blocked)
    for file_path, line_no, usage in whitelist_usages:
        log_info("whitelisted SIMT C++ API ignored: {}:{}: {}".format(
            file_path, line_no, usage))

    if not blocked_usages:
        log_info("no blocked SIMT C++ API usage in {}".format(repo_name))
        return 0

    log_error("blocked SIMT C++ API usage in {}:".format(repo_name))
    for file_path, line_no, usage in blocked_usages:
        print("    {}:{}: {}".format(file_path, line_no, usage))
    log_error("newly added non-whitelisted Simt namespace APIs are not allowed; "
              "please use SIMT C APIs instead")
    return 1


if __name__ == "__main__":
    sys.exit(main())
