# Design Notes

## B2 — idempotency key

State exactly what key your `cost_tag_check.py` uses to decide a plan has already been
checked/reported on. Use the word "idempotency" in your explanation.

**`cost_tag_check.py` is stateless: it does not use any key to decide whether a plan was already
checked or reported.** It reads the plan, prints a report and returns an exit code. It stores
nothing, reads nothing from earlier runs, and has no "already reported" record.

**Idempotency comes from that statelessness plus deterministic output**, not from a lookup. The
output and exit code are a pure function of the plan's content. Running it twice on an unchanged
plan produces identical output and the same exit code. Violations are de-duplicated and sorted, so
nothing is repeated and even the order cannot vary. There is no earlier-run state that could make
a second run behave differently, so a pass/fail cannot flip between runs.

**Logical key (a definition, not an implementation).** If a later component needs to say "this
exact finding has already been reported", the logical idempotency key for a finding would be:

    SHA-256(canonicalized Terraform plan JSON) + Terraform resource address

where "canonicalized" means the plan parsed as JSON and re-serialized with sorted keys and no
insignificant whitespace, so formatting differences do not change the digest, and the address
(for example `aws_s3_bucket.scratch`) picks out the resource within that plan. **This checker does
not calculate, print, store or look up that key.** The key is documented here only so that a
future reporter would deduplicate on a well-defined value.

I deliberately did not add a persisted "seen plans" store. A store would make a repeat run print
less (or nothing), and could turn a real failure into a silent pass the second time, which is
exactly the flipped pass/fail the task rules out. The tests cover repeatability: the same file run
twice, a byte-identical copy at a different path (same output), a plan changed in a way that
matters (different output), no duplicated or reordered lines, and the fixture left unchanged.

## B3 — MCP wrapper

Which MCP transport did you use, and why? What can your tool access, and how did you limit
that? What input does it read that you don't control, and how do you handle it?

**Transport: stdio.** The server (`python -m mcp_server`, run with the project root as the working
directory) is started by the MCP client as a child process and talks over its stdin/stdout. That
means there is no network listener, no port, no authentication to get wrong, and only the client
that launched it can talk to it. HTTP would add an exposed endpoint for a local, read-only tool
that does not need one. Because stdout carries the protocol, the server never prints to it.

**What the tool can access.** One tool, `check_plan(plan_path)`, registered by the official MCP
Python SDK (`mcp` 2.x). It is read-only (annotated `readOnlyHint`), exposes no resources or
prompts, and can only read one `.json` file inside the project directory. It returns
`{valid, missing_resource_addresses}`. It does not write, run commands, or call the network. The
validation is the same `find_violations()` the B2 script uses, so the CLI and the tool cannot
disagree.

**How access is limited.**
- The path is resolved (following symlinks and `..`) and must land inside the project root.
  Relative paths are relative to the project, not the process's working directory. Containment is
  checked before existence, and every outside-path failure returns the same message, so the tool
  cannot be used to find out which files exist elsewhere.
- Symlinks that point outside the project, symlinked directories, chains and `..` through a
  symlink are all denied. A symlink that stays inside the project is allowed.
- The file is opened with `O_NOFOLLOW` and `O_NONBLOCK`, then checked on the open descriptor:
  it must be a regular file (no directories, FIFOs or devices), at most 5 MiB, and (on Linux) its
  real location is re-checked against the root. This narrows the window for a symlink swapped in
  between the check and the open. A directory swapped in higher up that window cannot be fully
  closed by a path-based check; that is an accepted limit for a local tool.
- Only `.json` files are accepted.

**Input I don't control, and how it is handled.** Both the path and the plan file's content are
untrusted. The content is only ever parsed with `json.loads`: it is never evaluated, imported,
used as a path, or passed to a command, and a test scans the server source for such primitives.
Parsing failures (bad JSON, bad UTF-8, absurdly deep nesting, a non-object top level, JSON that
is not a plan) become short fixed-text tool errors that never echo file content or absolute
paths. Anything unexpected is turned by the SDK into a generic error, and the details stay on the
server. One thing does pass through: resource addresses from the plan appear in the result. They
are returned as plain data and the server's instructions tell the client to treat them as data,
but a client that feeds them to a model should still treat them as untrusted text.

## Any other decision with a non-obvious alternative

**Plan with no `resource_changes` key.** `terraform show -json` omits the key when a plan changes
nothing. Treating that as an error would fail every no-op pipeline run, so such a plan passes with
nothing checked. To avoid a wrong file passing silently (`{}`, or some other JSON), the plan must
still contain a string `format_version`; otherwise the exit code is 2. A `resource_changes` that
is present but not a list, or an entry with a malformed `change`, `actions` or missing `address`,
also exits 2 instead of being skipped. The alternative, skipping anything unrecognised, would let
a malformed plan look clean.

**Exit codes: 0 / 1 / 2.** Violations (1) are kept distinct from unreadable input (2), so a
pipeline can tell "untagged resources" from "the check itself could not run".

**Access check: the landlord account is the boundary, not the property.** A manager can read every
report under their account, so reports on different properties of the same landlord are allowed.
Blank account IDs never match each other, and duplicate tenant or property IDs are ambiguous and
denied, so the check fails closed rather than choosing a record.

**B0 RBAC.** The Role allows only `get` on the one ConfigMap `haven-config`, matching the single
call the app makes. `list`/`watch` or a wider Role would have worked but grant more than needed.

**Known limitation: `tags_all` unknown at plan time.** The specified rule reads effective tags from
`tags_all` when that key is present in `change.after`, otherwise from `tags`. Provider
`default_tags` only appear in `tags_all`, and for a resource being created `tags_all` is often
"known after apply": Terraform then leaves it out of `change.after` and lists it in
`change.after_unknown`. The check falls back to `tags`, so a resource whose `landlord_account_id`
comes only from `default_tags` can be reported as missing the tag at plan time. I kept the rule as
specified and did not consult `after_unknown`. The check can err on the side of reporting a
missing tag; it cannot pass a resource that lacks one. Setting the tag on the resource, or
checking a plan where `tags_all` is known, avoids it. A test pins this behaviour so a change to it
would be deliberate.

**Malformed input to the access check.** A `None` actor or report, a collection that is not a
list, tuple or set, and records missing the expected attributes all return `False` instead of
raising. The authorization rule itself (the property's landlord account must equal the manager's)
is unchanged.

**Choices that go beyond the written spec, reviewed and kept (or not).**
- *Readiness `initialDelaySeconds: 2` (k8s/deployment.yaml).* Kept, but it is cosmetic. The
  original probe had no delay, and the "before" capture in `TERMINAL_LOG.md` shows a
  `connection refused` readiness event while the server was still starting. The pod becomes ready
  without the delay; the delay only avoids that spurious start-up event. One line, no risk.
- *`.json` extension required by the MCP tool.* Kept. The tool exists for `terraform show -json`
  output, and the extension is checked before the file is opened, so the tool cannot be used to
  probe whether other files in the project exist or what format they are in. It is not a directory
  allow-list. The cost is that a plan saved under another extension must be renamed.
- *`format_version` required when `resource_changes` is absent.* Kept; see the missing-key
  decision above. Without it, `{}` or any unrelated JSON would pass as an empty plan.
- *Exit codes 0 / 1 / 2, and exit 2 with a usage message when the CLI gets no argument (or more
  than one).* Kept. The spec requires a non-zero code for a failing plan; using 2 for "could not
  run" lets a pipeline tell untagged resources apart from a broken invocation or unreadable plan.
