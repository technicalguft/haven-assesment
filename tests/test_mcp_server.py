"""
Tests for mcp_server: the single `check_plan` tool, and the handling of untrusted paths/plans.

Unit tests call check_plan_file() with a throwaway project root in tmp_path. Interface tests use
the real MCP client against the server in memory, plus one end-to-end run over stdio.
"""
import ast
import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.server.mcpserver.exceptions import ToolError

from mcp_server import server
from mcp_server.server import PROJECT_ROOT, build_server, check_plan_file

STDIO_TIMEOUT_SECONDS = 30
FIXTURE = PROJECT_ROOT / "fixtures" / "plan.json"
FIXTURE_MISSING = [
    "aws_lambda_function.mls_feed_sync",
    "aws_s3_bucket.listing_media",
    "aws_s3_bucket.scratch",
]
GOOD_PLAN = {
    "format_version": "1.2",
    "resource_changes": [
        {
            "address": "aws_s3_bucket.ok",
            "change": {"actions": ["create"], "after": {"tags": {"landlord_account_id": "la-001"}}},
        }
    ],
}


@pytest.fixture
def project(tmp_path):
    """A fake project root with a plan inside it, and a 'secret' file next to it, outside."""
    root = tmp_path / "project"
    root.mkdir()
    (root / "plan.json").write_text(json.dumps(GOOD_PLAN))
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.json").write_text(json.dumps(GOOD_PLAN))
    return root


def run(coro):
    return asyncio.run(coro)


def denied(path, root):
    with pytest.raises(ToolError) as exc:
        check_plan_file(path, root)
    return str(exc.value)


# --- tool behaviour (unit) -----------------------------------------------------------------------


def test_valid_plan(project):
    result = check_plan_file("plan.json", project)
    assert result.valid is True
    assert result.missing_resource_addresses == []


def test_invalid_plan_lists_missing_addresses_sorted(project):
    shutil.copy(FIXTURE, project / "fx.json")
    result = check_plan_file("fx.json", project)
    assert result.valid is False
    assert result.missing_resource_addresses == FIXTURE_MISSING


def test_result_matches_the_b2_checker_for_the_real_fixture():
    from scripts.cost_tag_check import find_violations

    expected = find_violations(json.loads(FIXTURE.read_text()))[1]
    assert check_plan_file("fixtures/plan.json").missing_resource_addresses == expected


def test_plan_without_resource_changes_is_valid(project):
    (project / "empty.json").write_text(json.dumps({"format_version": "1.2"}))
    assert check_plan_file("empty.json", project).valid is True


def test_relative_paths_resolve_against_project_not_cwd(project, tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert check_plan_file("plan.json", project).valid is True


def test_absolute_path_inside_project_is_allowed(project):
    assert check_plan_file(str(project / "plan.json"), project).valid is True


# --- input validation ----------------------------------------------------------------------------


def test_missing_file(project):
    assert "inside the project" in denied("nope.json", project)


def test_invalid_json(project):
    (project / "bad.json").write_text("{not json")
    assert "not valid JSON" in denied("bad.json", project)


def test_invalid_utf8(project):
    (project / "bad.json").write_bytes(b"\xff\xfe\x00bad")
    assert "not valid JSON" in denied("bad.json", project)


def test_empty_file(project):
    (project / "empty.json").write_bytes(b"")
    assert "not valid JSON" in denied("empty.json", project)


@pytest.mark.parametrize("body", ["[]", '"text"', "42", "null", "true", "[{}]"])
def test_non_object_json_is_rejected(project, body):
    (project / "x.json").write_text(body)
    assert "must be an object" in denied("x.json", project)


@pytest.mark.parametrize("body", ["{}", '{"unrelated": 1}', '{"resource_changes": {}}'])
def test_object_that_is_not_a_plan_is_rejected(project, body):
    (project / "x.json").write_text(body)
    assert "not a valid Terraform plan" in denied("x.json", project)


def test_deeply_nested_json_is_an_error_not_a_crash(project):
    (project / "deep.json").write_text("[" * 200_000 + "]" * 200_000)
    assert "not valid JSON" in denied("deep.json", project)


@pytest.mark.parametrize("bad", ["", "   ", "plan\x00.json", None, 7])
def test_empty_or_malformed_path_arguments(project, bad):
    assert "non-empty path" in denied(bad, project)


def test_only_json_files_are_read(project):
    (project / "notes.txt").write_text(json.dumps(GOOD_PLAN))
    assert ".json extension" in denied("notes.txt", project)


def test_directory_is_not_a_plan(project):
    (project / "dir.json").mkdir()
    assert "not a regular file" in denied("dir.json", project)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
def test_fifo_is_rejected_without_hanging(project):
    os.mkfifo(project / "pipe.json")
    assert "not a regular file" in denied("pipe.json", project)


def test_oversized_file_is_rejected(project, monkeypatch):
    monkeypatch.setattr(server, "MAX_PLAN_BYTES", 100)
    (project / "big.json").write_text(json.dumps({"pad": "x" * 500}))
    assert "larger than" in denied("big.json", project)


# --- confinement to the project directory ---------------------------------------------------------


def test_dotdot_traversal_is_denied(project):
    assert "inside the project" in denied("../outside/secret.json", project)


def test_absolute_path_outside_project_is_denied(project):
    assert "inside the project" in denied(str(project.parent / "outside" / "secret.json"), project)


def test_sibling_directory_with_same_prefix_is_denied(project):
    # /…/project-evil must not pass a naive startswith("/…/project") check.
    evil = project.parent / "project-evil"
    evil.mkdir()
    (evil / "plan.json").write_text(json.dumps(GOOD_PLAN))
    assert "inside the project" in denied(str(evil / "plan.json"), project)


def _symlink(link, target, **kw):
    try:
        os.symlink(target, link, **kw)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")


def test_symlink_to_file_outside_project_is_denied(project):
    _symlink(project / "link.json", project.parent / "outside" / "secret.json")
    assert "inside the project" in denied("link.json", project)


def test_symlinked_directory_pointing_outside_is_denied(project):
    _symlink(project / "linkdir", project.parent / "outside", target_is_directory=True)
    assert "inside the project" in denied("linkdir/secret.json", project)


def test_chained_symlinks_escaping_the_project_are_denied(project):
    _symlink(project / "hop2.json", project.parent / "outside" / "secret.json")
    _symlink(project / "hop1.json", project / "hop2.json")
    assert "inside the project" in denied("hop1.json", project)


def test_dotdot_through_a_symlink_is_denied(project):
    _symlink(project / "linkdir", project.parent / "outside", target_is_directory=True)
    assert "inside the project" in denied("linkdir/../outside/secret.json", project)


def test_symlink_loop_is_denied_cleanly(project):
    _symlink(project / "a.json", project / "b.json")
    _symlink(project / "b.json", project / "a.json")
    # Depending on the Python version the loop is caught by resolve() or by open(); either way
    # it is a clean ToolError that reveals nothing.
    message = denied("a.json", project)
    assert message in ("plan_path must be an existing file inside the project directory", "plan file cannot be opened")
    assert str(project) not in message


def test_symlink_that_stays_inside_the_project_is_allowed(project):
    _symlink(project / "alias.json", project / "plan.json")
    assert check_plan_file("alias.json", project).valid is True


def test_errors_do_not_reveal_whether_outside_files_exist(project):
    exists = denied("../outside/secret.json", project)
    missing = denied("../outside/does-not-exist.json", project)
    assert exists == missing


def test_errors_do_not_leak_paths_or_contents(project):
    (project / "bad.json").write_text("TOP-SECRET-CONTENT {")
    messages = [
        denied("bad.json", project),
        denied("../outside/secret.json", project),
        denied("nope.json", project),
    ]
    for message in messages:
        assert "TOP-SECRET-CONTENT" not in message
        assert str(project.parent) not in message


# --- plan content is untrusted data ---------------------------------------------------------------


def test_hostile_plan_content_is_returned_as_data_and_never_acted_on(project, tmp_path, monkeypatch):
    marker = tmp_path / "pwned"
    hostile = {
        "format_version": "1.2",
        "resource_changes": [
            {
                "address": f"$(touch {marker}); `touch {marker}`; ../../etc/passwd",
                "change": {
                    "actions": ["create"],
                    "after": {"tags": {"__import__('os').system('x')": "y"}, "cmd": "touch pwned"},
                },
            },
            {"address": "../../../outside/secret.json", "change": {"actions": ["create"], "after": {"tags": {}}}},
        ],
    }
    (project / "hostile.json").write_text(json.dumps(hostile))
    monkeypatch.chdir(tmp_path)
    result = check_plan_file("hostile.json", project)
    assert result.valid is False
    assert sorted(result.missing_resource_addresses) == sorted(r["address"] for r in hostile["resource_changes"])
    assert not marker.exists() and not (tmp_path / "pwned").exists()


def test_server_source_has_no_code_execution_primitives():
    tree = ast.parse((PROJECT_ROOT / "mcp_server" / "server.py").read_text())
    banned_calls = {"eval", "exec", "compile", "__import__", "system", "popen", "run", "loads_unsafe"}
    banned_modules = {"subprocess", "pickle", "marshal", "shelve", "yaml", "importlib", "runpy", "ctypes"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            # server.run is the MCP transport; the only allowed `.run(` call
            if name == "run":
                assert getattr(func, "attr", "") == "run" and ast.unparse(func) == "mcp.run"
            else:
                assert name not in banned_calls, f"banned call {name}"
        if isinstance(node, ast.Import):
            assert not {a.name.split(".")[0] for a in node.names} & banned_modules
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] not in banned_modules


# --- MCP interface: exactly one tool --------------------------------------------------------------


def test_exactly_one_tool_is_registered():
    async def go():
        async with Client(build_server()) as client:
            return (await client.list_tools()).tools

    tools = run(go())
    assert [t.name for t in tools] == ["check_plan"]


def test_tool_schema_and_annotations():
    async def go():
        async with Client(build_server()) as client:
            return (await client.list_tools()).tools[0]

    tool = run(go())
    assert set(tool.input_schema["properties"]) == {"plan_path"}
    assert tool.input_schema["required"] == ["plan_path"]
    assert set(tool.output_schema["properties"]) == {"valid", "missing_resource_addresses"}
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.destructive_hint is False
    assert tool.annotations.open_world_hint is False


def test_no_resources_or_prompts_are_exposed():
    async def go():
        async with Client(build_server()) as client:
            return await client.list_resources(), await client.list_prompts()

    resources, prompts = run(go())
    assert resources.resources == [] and prompts.prompts == []


# --- MCP interface: invoking the tool -------------------------------------------------------------


def call(arguments, tool="check_plan"):
    async def go():
        async with Client(build_server()) as client:
            return await client.call_tool(tool, arguments)

    return run(go())


def test_call_returns_valid_and_missing_resource_addresses():
    result = call({"plan_path": "fixtures/plan.json"})
    assert result.is_error is False
    assert result.structured_content == {"valid": False, "missing_resource_addresses": FIXTURE_MISSING}


def test_repeated_calls_are_identical():
    first = call({"plan_path": "fixtures/plan.json"})
    second = call({"plan_path": "fixtures/plan.json"})
    assert first.structured_content == second.structured_content


@pytest.mark.parametrize("path", ["../outside.json", "/etc/passwd", "/etc/hostname.json", "missing.json"])
def test_call_with_bad_path_is_a_tool_error(path):
    result = call({"plan_path": path})
    assert result.is_error is True
    assert result.structured_content is None


def test_call_with_non_object_json_is_a_tool_error(tmp_path, monkeypatch):
    plan = tmp_path / "list.json"
    plan.write_text("[]")
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    result = call({"plan_path": "list.json"})
    assert result.is_error is True
    assert "must be an object" in result.content[0].text


@pytest.mark.parametrize("arguments", [{}, {"plan_path": 5}, {"plan_path": "x", "extra": 1}])
def test_call_with_wrong_arguments_is_an_error(arguments):
    assert call(arguments).is_error is True


def test_calling_an_unregistered_tool_is_an_error():
    assert call({"plan_path": "fixtures/plan.json"}, tool="read_file").is_error is True


# --- stdio transport, end to end ------------------------------------------------------------------


def test_stdio_transport_end_to_end():
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server"], cwd=str(PROJECT_ROOT))

    async def go():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            ok = await client.call_tool("check_plan", {"plan_path": "fixtures/plan.json"})
            bad = await client.call_tool("check_plan", {"plan_path": "../../etc/passwd"})
            return tools, ok, bad

    # A hung server must fail this test, not the whole CI job.
    tools, ok, bad = run(asyncio.wait_for(go(), timeout=STDIO_TIMEOUT_SECONDS))
    assert [t.name for t in tools] == ["check_plan"]
    assert ok.structured_content == {"valid": False, "missing_resource_addresses": FIXTURE_MISSING}
    assert bad.is_error is True


def test_protocol_stdout_is_not_polluted_by_application_logging():
    # Run the real server as a subprocess with application logging at DEBUG, one explicit log
    # line, and a tool call that crashes (the SDK logs the traceback). stdout is the protocol
    # channel: every line on it must be a JSON-RPC message, and every log byte must be on stderr.
    code = (
        "import logging\n"
        "logging.basicConfig(level=logging.DEBUG)\n"
        "logging.getLogger('mcp_server').warning('APP-LOG-LINE')\n"
        "from mcp_server import server\n"
        "def crash(*args, **kwargs):\n"
        "    raise RuntimeError('CRASH-DETAIL-MUST-STAY-ON-SERVER')\n"
        "server.check_plan_file = crash\n"
        "server.main()\n"
    )
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "stdout-test", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "check_plan", "arguments": {"plan_path": "x.json"}}},
    ]
    # Behave like a real client: keep stdin open until the last response has arrived (the server
    # exits on stdin EOF, which would cut off the in-flight call). A watchdog kills a hung server.
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=PROJECT_ROOT,
    )
    watchdog = threading.Timer(STDIO_TIMEOUT_SECONDS, proc.kill)
    watchdog.start()
    try:
        for message in messages:
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
        lines = []
        for line in proc.stdout:  # blocks until the server writes; ends if the watchdog kills it
            lines.append(line)
            if line.strip() and json.loads(line).get("id") == 3:
                break
        # communicate() closes stdin itself. Closing it first works on Python 3.12+ but raises
        # "I/O operation on closed file" on 3.11, which is what CI uses.
        rest, stderr = proc.communicate(timeout=STDIO_TIMEOUT_SECONDS)
        lines += rest.splitlines()
    finally:
        watchdog.cancel()
        proc.kill()
        proc.wait()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
    done = types.SimpleNamespace(stdout="".join(lines), stderr=stderr)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    parsed = [json.loads(line) for line in lines]  # any non-JSON line on stdout fails here
    assert parsed and all(p.get("jsonrpc") == "2.0" for p in parsed)

    by_id = {p["id"]: p for p in parsed if "id" in p}
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == ["check_plan"]
    assert by_id[3]["result"]["isError"] is True

    assert "APP-LOG-LINE" in done.stderr
    assert "CRASH-DETAIL-MUST-STAY-ON-SERVER" in done.stderr  # logged server-side...
    for secret in ("APP-LOG-LINE", "CRASH-DETAIL-MUST-STAY-ON-SERVER", "Traceback"):
        assert secret not in done.stdout  # ...and never on the protocol channel or to the client
