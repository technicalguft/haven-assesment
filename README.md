# Haven — Platform Infrastructure Assessment

Haven is a multi-tenant real estate platform.

## Domain model

```
LandlordAccount  (the billing unit)
  └── Property
        └── Tenant
              └── ScreeningReport  (SSN, credit score)

PropertyManager  (scoped to exactly one LandlordAccount)
```

A `LandlordAccount` is the billing unit — every property, every tenant, every report underneath
it rolls up to exactly one. A `PropertyManager` is scoped to exactly one `LandlordAccount` and
everything under it.

This codebase currently tags and checks access using whatever ID happened to be on hand when
each piece was written — that reflects how it was built, not a spec to replicate.

## Setup

Use this repository as a template, create your own repository from it, and push your work there.
Pushing runs the checks in `.github/workflows/verify.yml`.

You need:

- Python 3.11 or newer
- Docker, `kubectl` and [`kind`](https://kind.sigs.k8s.io/) for B0 (on Windows, use WSL or Git
  Bash)

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

Run the tests as `python -m pytest` from the activated virtual environment. A bare `pytest` can
resolve to a system-wide install (for example `/usr/bin/pytest`), which cannot see the packages in
`.venv` and fails at collection with `ModuleNotFoundError: No module named 'mcp'`. On Debian and
Ubuntu the system Python is externally managed, so do not `pip install` into it; use the virtual
environment. `requirements.txt` installs everything the tests need, including the official MCP
Python SDK (`mcp`), which requires Python 3.10 or newer.

For B0, the commands `scripts/verify_b0.sh` runs, one at a time:

```bash
kind create cluster --name haven
docker build -t haven/photo-api:dev service/
kind load docker-image haven/photo-api:dev --name haven
kubectl apply -f k8s/
kubectl -n haven get pods
kubectl -n haven port-forward svc/photo-api 8080:80    # then: curl localhost:8080/
```

## Running the MCP server (B3)

The MCP server exposes one tool, `check_plan`, over stdio. It needs Python 3.10 or newer (CI uses
3.11) and the official MCP Python SDK, which `requirements.txt` already lists.

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m mcp_server                                   # run from the project root
```

Run it from the project root: `-m mcp_server` finds the package through the working directory.
Started by hand it prints nothing and waits for MCP messages on stdin (Ctrl-D or Ctrl-C to stop);
it is meant to be launched by an MCP client. An example client entry:

```json
{
  "mcpServers": {
    "haven-cost-tag-check": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["-m", "mcp_server"],
      "cwd": "/absolute/path/to/haven-infra-assessment"
    }
  }
}
```

If your client has no `cwd` setting, set `PYTHONPATH` to the project root instead.

`check_plan(plan_path)` takes the path of a `terraform show -json` file and returns
`{"valid": bool, "missing_resource_addresses": [...]}`. Only `.json` files inside the project
directory, up to 5 MiB, are read; relative paths are relative to the project root. See
`DESIGN_NOTES.md` for the security decisions. The server's tests: `python -m pytest tests/test_mcp_server.py`.

## What not to modify

`app/seed_data.py`, `app/models.py`, `fixtures/plan.json` and everything under `service/` — the
assignment's checks assume these are unchanged. Do B0 by changing `k8s/` only.

## Where things are

| Path | Task |
|---|---|
| `k8s/`, `service/`, `B0.md` | B0 |
| `ASK.md` | Fill in before B2 |
| `app/access_control.py`, `scripts/cost_tag_check.py` | B2 — stubs to implement |
| `mcp_server/` | B3 — you create this |
| `TERMINAL_LOG.md` | B0 before/after output (you create this) |
| `DESIGN_NOTES.md` | B2 idempotency key and B3 questions |
| `.ai-conversations/` | Curated AI session evidence: prompts, AI replies, and one corrected AI mistake (see its `README.md`) |

## Recording

Recording link: https://drive.google.com/file/d/1sn3aR0njmDX-gmiYMFlz5arJDaauoXRi/view?usp=sharing
