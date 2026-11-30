from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

PASSED = "PASSED"
FAILED = "FAILED"
SKIPPED = "SKIPPED"
ERROR = "ERROR"
XFAIL = "XFAIL"
STATUSES = (FAILED, PASSED, SKIPPED, ERROR, XFAIL)
RESULT_MARKER = "::codegraph-swebench-result::"
START_TEST_OUTPUT = ">>>>> Start Test Output"
END_TEST_OUTPUT = ">>>>> End Test Output"
BAD_OUTPUT_MARKERS = (
    ">>>>> Patch Apply Failed",
    ">>>>> Reset Failed",
    ">>>>> Tests Errored",
    ">>>>> Tests Timed Out",
)
TEST_RETURNCODE_PATH = "/tmp/codegraph-swebench-test-returncode"


# Functions below follow the SWE-bench 3.0.17 Python log parsers.
def parse_pytest(log: str) -> dict[str, str]:
    result = {}
    for line in log.split("\n"):
        if not line.startswith(STATUSES):
            continue
        if line.startswith(FAILED):
            line = line.replace(" - ", " ")
        parts = line.split()
        if len(parts) > 1:
            result[parts[1]] = parts[0]
    return result


def parse_pytest_options(log: str) -> dict[str, str]:
    option_pattern = re.compile(r"(.*?)\[(.*)\]")
    result = {}
    for line in log.split("\n"):
        if not line.startswith(STATUSES):
            continue
        if line.startswith(FAILED):
            line = line.replace(" - ", " ")
        parts = line.split()
        if len(parts) <= 1:
            continue
        match = option_pattern.search(parts[1])
        if match:
            main, option = match.groups()
            if (
                option.startswith("/")
                and not option.startswith("//")
                and "*" not in option
            ):
                option = "/" + option.split("/")[-1]
            test = f"{main}[{option}]"
        else:
            test = parts[1]
        result[test] = parts[0]
    return result


def parse_pytest_v2(log: str) -> dict[str, str]:
    result = {}
    escapes = "".join(chr(char) for char in range(1, 32))
    translator = str.maketrans("", "", escapes)
    for line in log.split("\n"):
        line = re.sub(r"\[(\d+)m", "", line).translate(translator)
        if line.startswith(STATUSES):
            if line.startswith(FAILED):
                line = line.replace(" - ", " ")
            parts = line.split()
            if len(parts) >= 2:
                result[parts[1]] = parts[0]
        elif any(line.endswith(status) for status in STATUSES):
            parts = line.split()
            if len(parts) >= 2:
                result[parts[0]] = parts[1]
    return result


def parse_django(log: str) -> dict[str, str]:
    result = {}
    previous = None
    for line in log.split("\n"):
        line = line.strip()
        if "--version is equivalent to version" in line:
            result["--version is equivalent to version"] = PASSED
        if " ... " in line:
            previous = line.split(" ... ")[0]
        for suffix in (" ... ok", " ... OK", " ...  OK"):
            if line.endswith(suffix):
                if line.strip().startswith(
                    "Applying sites.0002_alter_domain_unique...test_no_migrations"
                ):
                    line = line.split("...", 1)[-1].strip()
                result[line.rsplit(suffix, 1)[0]] = PASSED
                break
        if " ... skipped" in line:
            result[line.split(" ... skipped")[0]] = SKIPPED
        if line.endswith(" ... FAIL"):
            result[line.split(" ... FAIL")[0]] = FAILED
        if line.startswith("FAIL:"):
            result[line.split()[1].strip()] = FAILED
        if line.endswith(" ... ERROR"):
            result[line.split(" ... ERROR")[0]] = ERROR
        if line.startswith("ERROR:"):
            result[line.split()[1].strip()] = ERROR
        if line.lstrip().startswith("ok") and previous is not None:
            result[previous] = PASSED
    patterns = [
        (
            r"^(.*?)\s\.\.\.\sTesting\ against\ Django\ installed\ in "
            r"((?s:.*?))\ silenced\)\.\nok$"
        ),
        r"^(.*?)\s\.\.\.\sInternal\ Server\ Error:\ \/(.*)\/\nok$",
        (
            r"^(.*?)\s\.\.\.\sSystem check identified no issues "
            r"\(0 silenced\)\nok$"
        ),
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, log, re.MULTILINE):
            result[match.group(1)] = PASSED
    return result


def parse_seaborn(log: str) -> dict[str, str]:
    result = {}
    for line in log.split("\n"):
        if line.startswith(FAILED):
            result[line.split()[1]] = FAILED
        elif f" {PASSED} " in line:
            parts = line.split()
            if parts[1] == PASSED:
                result[parts[0]] = PASSED
        elif line.startswith(PASSED):
            parts = line.split()
            result[parts[1]] = PASSED
    return result


def parse_sympy(log: str) -> dict[str, str]:
    result = {}
    for match in re.findall(r"(_*) (.*)\.py:(.*) (_*)", log):
        result[f"{match[1]}.py:{match[2]}"] = FAILED
    for line in log.split("\n"):
        line = line.strip()
        if not line.startswith("test_"):
            continue
        if line.endswith(" E"):
            result[line.split()[0]] = ERROR
        elif line.endswith(" F"):
            result[line.split()[0]] = FAILED
        elif line.endswith(" ok"):
            result[line.split()[0]] = PASSED
    return result


def parse_matplotlib(log: str) -> dict[str, str]:
    normalized = (
        log.replace("MouseButton.LEFT", "1").replace("MouseButton.RIGHT", "3")
    )
    return parse_pytest(normalized)


PARSERS = {
    "django": parse_django,
    "matplotlib": parse_matplotlib,
    "pytest": parse_pytest,
    "pytest_options": parse_pytest_options,
    "pytest_v2": parse_pytest_v2,
    "seaborn": parse_seaborn,
    "sympy": parse_sympy,
}


def _resolve_case(case: str, status_map: dict[str, str]) -> str | None:
    if case in status_map:
        return case
    if case.count("[") > case.count("]"):
        matches = [key for key in status_map if key.startswith(case)]
        passing = {PASSED, XFAIL}
        if matches and len({status_map[key] in passing for key in matches}) == 1:
            return matches[0]
    return None


def _test_passed(case: str, status_map: dict[str, str]) -> bool:
    key = _resolve_case(case, status_map)
    return key is not None and status_map[key] in {PASSED, XFAIL}


def _test_maintained(case: str, status_map: dict[str, str]) -> bool:
    key = _resolve_case(case, status_map)
    return _test_passed(case, status_map) or (
        key is not None and status_map[key] == SKIPPED
    )


def _test_failed(case: str, status_map: dict[str, str]) -> bool:
    key = _resolve_case(case, status_map)
    return key is None or status_map[key] in {FAILED, ERROR, SKIPPED}


def _grade(
    expected: list[str],
    status_map: dict[str, str],
    *,
    pass_to_pass: bool,
) -> dict[str, Any]:
    success = []
    failure = []
    for test_id in expected:
        maintained = (
            _test_maintained(test_id, status_map)
            if pass_to_pass
            else _test_passed(test_id, status_map)
        )
        if maintained:
            success.append(test_id)
        elif _test_failed(test_id, status_map):
            failure.append(test_id)
    total = len(success) + len(failure)
    return {
        "success": success,
        "failure": failure,
        "skipped": [
            test_id
            for test_id in expected
            if test_id not in success and test_id not in failure
        ],
        "score": len(success) / total if total else 1.0,
        "status": {
            test_id: status_map.get(_resolve_case(test_id, status_map) or "")
            for test_id in expected
        },
    }


def main() -> int:
    contract = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    parser = PARSERS.get(contract["log_parser"])
    if parser is None:
        raise ValueError(
            f"unsupported SWE-bench log parser: {contract['log_parser']}"
        )
    command = " ".join(
        [contract["test_command"], *contract["test_directives"]]
    )
    script = "\n".join(
        [
            "set -o pipefail",
            "source /opt/miniconda3/bin/activate || exit 1",
            "conda activate testbed || exit 1",
            "git config --global --add safe.directory /testbed",
            *contract.get("eval_commands", []),
            contract.get("install_command", ":"),
            f"rm -f {TEST_RETURNCODE_PATH}",
            f"printf '%s\\n' '{START_TEST_OUTPUT}'",
            command,
            f"test_rc=$?; printf '%s\\n' \"$test_rc\" > {TEST_RETURNCODE_PATH}",
            f"printf '%s\\n' '{END_TEST_OUTPUT}'",
        ]
    )
    completed_returncode = -1
    try:
        completed = subprocess.run(
            ["/bin/bash", "-lc", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=1740,
            check=False,
        )
        output = completed.stdout
        completed_returncode = completed.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        timed_out = True

    test_returncode_path = Path(TEST_RETURNCODE_PATH)
    returncode = (
        int(test_returncode_path.read_text(encoding="utf-8").strip())
        if test_returncode_path.is_file()
        else completed_returncode
    )
    log_valid = (
        not timed_out
        and not any(marker in output for marker in BAD_OUTPUT_MARKERS)
        and START_TEST_OUTPUT in output
        and END_TEST_OUTPUT in output
    )
    test_output = (
        output.split(START_TEST_OUTPUT, 1)[1].split(END_TEST_OUTPUT, 1)[0]
        if log_valid
        else ""
    )
    status_map = parser(test_output)
    fail_to_pass = _grade(
        contract["fail_to_pass"],
        status_map,
        pass_to_pass=False,
    )
    pass_to_pass = _grade(
        contract["pass_to_pass"],
        status_map,
        pass_to_pass=True,
    )
    f2p = fail_to_pass["score"]
    p2p = pass_to_pass["score"]
    if f2p == 1 and p2p == 1:
        resolution_status = "RESOLVED_FULL"
    elif 0 < f2p < 1 and p2p == 1:
        resolution_status = "RESOLVED_PARTIAL"
    else:
        resolution_status = "RESOLVED_NO"
    passed = (
        log_valid
        and resolution_status == "RESOLVED_FULL"
    )
    result = {
        "tests_passed": passed,
        "resolution_status": resolution_status,
        "log_valid": log_valid,
        "timed_out": timed_out,
        "returncode": returncode,
        "command": command,
        "fail_to_pass": fail_to_pass,
        "pass_to_pass": pass_to_pass,
    }
    print(output, end="")
    print(RESULT_MARKER + json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
