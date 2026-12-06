# 02 — An AI testing mistake, found and corrected: the Python 3.11 test-harness bug

This file shows one real mistake the AI made, how it was found, and how it was fixed. Everything inside a quotation, code block or output block below is copied unchanged from the session log (after the redaction listed in [README.md](README.md)). The short italic notes are annotations written for this document; they are not part of the original conversation. `[L123]` is the line of the original session log.

## Summary

*The AI wrote an MCP stdio test that passed on Python 3.14, the only interpreter available in the development environment, and reported the work as passing. The AI itself had listed the untested Python 3.11 (the version CI uses) as a risk. When the suite was finally run on 3.11 in a container, that test failed. The cause was a mistake in the AI's test code, not in the server. The AI fixed the test without changing its assertions, and the suite then passed on both 3.11 and 3.14.*

## 1. The risk was flagged but not yet checked  `[L1265]`

*From the AI's compliance review, before anything had been run on 3.11:*

> - **Python version.** Everything ran only on 3.14, while CI uses 3.11.

## 2. The AI-written test code that contained the mistake  `[L866]`

*The AI's edit to `tests/test_mcp_server.py`. The two lines that matter are `proc.stdin.close()` followed by `proc.communicate(...)`:*

~~~~~python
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
        proc.stdin.close()
        rest, stderr = proc.communicate(timeout=STDIO_TIMEOUT_SECONDS)
        lines += rest.splitlines()
    finally:
        watchdog.cancel()
        proc.kill()
        proc.wait()
    done = types.SimpleNamespace(stdout="".join(lines), stderr=stderr)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
~~~~~

## 3. The command that exposed it  `[L1282]`

*The script the AI wrote to run the full suite on Python 3.11 in a throwaway container (fresh virtual environment, repository mounted read-only):*

~~~~~bash
cd <repo>
echo "### pull python:3.11-slim (public image, container only; nothing installed on the host)"
docker pull python:3.11-slim 2>&1 | tail -2
echo "### run: fresh venv inside the container, install from requirements.txt, run the whole suite"
echo "### repo is mounted READ-ONLY, bytecode and pytest cache disabled"
timeout 420 docker run --rm \
  -v "$PWD":/repo:ro -w /repo \
  -e PYTHONDONTWRITEBYTECODE=1 \
  python:3.11-slim bash -c '
    python --version
    python -m venv /tmp/v && /tmp/v/bin/pip install -q -r requirements.txt 2>&1 | tail -3
    /tmp/v/bin/python -c "from importlib.metadata import version; print(\"mcp\", version(\"mcp\"), \"| pytest\", version(\"pytest\"))"
    /tmp/v/bin/python -W error::ResourceWarning -m pytest -p no:cacheprovider -q
    echo "pytest exit=$?"
  '
echo "docker exit=$?"

~~~~~

## 4. The failure, as printed by the tool  `[L1304]`

*Output of that command, unedited. 193 tests passed and 1 failed:*

~~~~~text
### pull python:3.11-slim (public image, container only; nothing installed on the host)
Status: Downloaded newer image for python:3.11-slim
docker.io/library/python:3.11-slim
### run: fresh venv inside the container, install from requirements.txt, run the whole suite
### repo is mounted READ-ONLY, bytecode and pytest cache disabled
Python 3.11.18

[notice] A new release of pip is available: 24.0 -> 26.3
[notice] To update, run: python -m pip install --upgrade pip
mcp 2.3.0 | pytest 9.2.0
........................................................................ [ 37%]
........................................................................ [ 74%]
.................................................F                       [100%]
=================================== FAILURES ===================================
_________ test_protocol_stdout_is_not_polluted_by_application_logging __________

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
            proc.stdin.close()
>           rest, stderr = proc.communicate(timeout=STDIO_TIMEOUT_SECONDS)
                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

tests/test_mcp_server.py:450:
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _
/usr/local/lib/python3.11/subprocess.py:1209: in communicate
    stdout, stderr = self._communicate(input, endtime, timeout)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _

self = <Popen: returncode: -9 args: ['/tmp/v/bin/python', '-c', "import logging\nlo...>
input = None, endtime = 20750.823033367, orig_timeout = 30

    def _communicate(self, input, endtime, orig_timeout):
        if self.stdin and not self._communication_started:
            # Flush stdio buffer.  This might block, if the user has
            # been writing to .stdin in an uncontrolled fashion.
            try:
>               self.stdin.flush()
E               ValueError: I/O operation on closed file.

/usr/local/lib/python3.11/subprocess.py:2067: ValueError
=========================== short test summary info ============================
FAILED tests/test_mcp_server.py::test_protocol_stdout_is_not_polluted_by_application_logging
1 failed, 193 passed in 5.90s
Exception ignored in: <_io.FileIO name=13 mode='rb' closefd=True>
ResourceWarning: unclosed file <_io.TextIOWrapper name=13 encoding='UTF-8'>
Exception ignored in: <_io.FileIO name=15 mode='rb' closefd=True>
ResourceWarning: unclosed file <_io.TextIOWrapper name=15 encoding='UTF-8'>
pytest exit=1
docker exit=0
Shell cwd was reset to <repo>
~~~~~

## 5. The AI's diagnosis  `[L1326]`

*This is the diagnosis from the AI's final report for that turn. A shorter explanatory paragraph that the AI wrote just before making the fix is not preserved in the session log, so it is not shown and has not been reconstructed.*

> ## What the Python 3.11 run found
> - **First 3.11 run:** 193 passed, 1 failed. The failing test was `test_protocol_stdout_is_not_polluted_by_application_logging`.
> - **Cause:** my test closed `proc.stdin` before `communicate()`. On Python 3.11 that raises `ValueError: I/O operation on closed file`, and Python 3.12 and later tolerate it. My 3.14 runs never saw it, and CI's 3.11 job would have failed.
> - **The server was fine:** this was a test-harness bug, not a server bug.

## 6. The fix  `[L1309]`

*The AI's edit. The assertions in the test were not changed; only the pipe handling was:*

**Replaced:**

~~~~~python
        proc.stdin.close()
        rest, stderr = proc.communicate(timeout=STDIO_TIMEOUT_SECONDS)
        lines += rest.splitlines()
    finally:
        watchdog.cancel()
        proc.kill()
        proc.wait()
~~~~~

**With:**

~~~~~python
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
~~~~~

## 7. After the fix  `[L1320]`

*Output of re-running the suite on Python 3.11.18 (container) and on Python 3.14.4 (project virtual environment), unedited:*

~~~~~text
################ Python 3.11 container (fresh venv from requirements.txt, repo read-only)
Python 3.11.18

mcp 2.3.0 | pytest 9.2.0
........................................................................ [ 37%]
........................................................................ [ 74%]
..................................................                       [100%]
194 passed in 5.65s
pytest exit=0

################ Python 3.14 project venv (~/.venvs/haven)
Python 3.14.4
........................................................................ [ 37%]
........................................................................ [ 74%]
..................................................                       [100%]
194 passed in 4.09s
pytest exit=0

################ git
 M ASK.md
 M B0.md
 M DESIGN_NOTES.md
 M README.md
 M app/access_control.py
 M k8s/deployment.yaml
 M k8s/service.yaml
 M requirements.txt
 M scripts/cost_tag_check.py
 M tests/test_access_control.py
 M tests/test_cost_tag_check.py
?? TERMINAL_LOG.md
?? k8s/rbac.yaml
?? mcp_server/
?? tests/test_mcp_server.py
git diff --check exit=0
(protected diff above is empty if unchanged)
Shell cwd was reset to <repo>
~~~~~

*The AI's report of the result, `[L1326]`:*

> ## Results after the fix
> | Environment | Command | Result |
> |---|---|---|
> | Python 3.11.18, `python:3.11-slim` container, fresh venv from the edited `requirements.txt`, repo mounted read-only | `python -W error::ResourceWarning -m pytest -p no:cacheprovider -q` | **194 passed**, exit 0 |
> | Python 3.14.4, project venv `~/.venvs/haven` | same command | **194 passed**, exit 0 |
>
> - **SDK and pytest versions:** the 3.11 install resolved `mcp 2.3.0` and `pytest 9.2.0`. That settles the earlier question about the edited `mcp>=2.1,<3` installing cleanly.
> - **Git:** `git diff --check` exits 0. The protected files, seed data, `service/`, `verify_b0.sh`, the workflow and `conftest.py` still have an empty diff against `HEAD`.
>
> I pulled the public `python:3.11-slim` image to run this, and it is still in your local Docker. I installed nothing on the host, and the repo was mounted read-only.

## Other corrections the AI made in the same session

*Each is quoted from the AI's own reports.*

**The AI wrongly attributed a stray process to itself and said so later  `[L1265]`**

> ## Correction: I misattributed the stray port-forward
> I told you the `kubectl port-forward … 18080:80` I found earlier was left behind by my own runs, killed it, and wrote that into `B0.md`. That was wrong. I just found another one on 18080, started 14:14:52 (pid 14215). Its parent is your interactive shell, `-bash` (pid 6421). The first one (pid 9045) had the same parent, so it was also yours, and I killed a process that wasn't mine. I haven't touched pid 14215. The `B0.md` sentence saying it was "left running by my own earlier runs" is inaccurate and needs correcting. See action 3 below.

**An unverified dependency bound turned out to be wrong  `[L1224]`**

> ## Dependency change
> `requirements.txt` changed from `mcp>=2.0,<3` to `mcp>=2.1,<3`, with a comment about why. The old lower bound was wrong. I tested `mcp==2.0.0` and `mcp==2.0.1`, and both fail the same two tests: `test_stdio_transport_end_to_end` and `test_protocol_stdout_is_not_polluted_by_application_logging`. The 2.1.0 run passes all 58 MCP tests, and 2.3.0 passes all of them too.

**Two of the AI's own tests were wrong  `[L1038]`**

> - **A test of mine was wrong, twice.**
>   - **Hash test:** it removed the `notifier` entry, which is never checked, and expected different output. I fixed it to tag a failing resource instead.
>   - **stdout test:** it closed stdin immediately, and the server exits on EOF before an in-flight call can answer. That was a test artefact and not a server bug, so the test now keeps stdin open like a real client.
