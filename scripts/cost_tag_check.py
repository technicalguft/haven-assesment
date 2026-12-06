"""
B2, part 2 — implement the cost-tagging check.

Read fixtures/plan.json for the shape of a `terraform show -json` plan: a `resource_changes`
list, where each entry has a `type`, an `address`, and `change.after`.

Implement check_plan() so it:
  - Looks at every resource whose `change.actions` includes "create" or "update". A replace
    shows up as ["delete", "create"], so it counts. Skip everything else: "no-op", "read" and
    a pure "delete".
  - Only checks resources that can carry tags. An entry is taggable when `change.after` has a
    `tags` key (its value may be null or {}). An entry with no `tags` key, such as a lifecycle
    configuration, is not taggable and must not be flagged.
  - Reads a resource's effective tags from `tags_all` when that key is present, and from `tags`
    otherwise (provider default_tags only show up in `tags_all`).
  - Fails (returns a non-zero exit code) if the effective tags are missing `landlord_account_id`
    or it is blank. That tag identifies the real billing unit, per README.md's domain model —
    not whatever tag the resource happens to already carry.
  - Is idempotent: running this twice against the same plan file produces the same result,
    with no duplicate output and no flipped pass/fail.
  - Prints which specific resource address(es) are missing the tag.

Run manually: python scripts/cost_tag_check.py fixtures/plan.json

Exit codes: 0 = every checked resource is tagged, 1 = at least one is missing the tag,
2 = the plan could not be read or is not a Terraform plan. A plan with a `format_version` but no
`resource_changes` key (what Terraform emits when nothing changes) passes with nothing checked.

Idempotency: this checker is stateless. It reads the plan, prints a report and returns an exit
code; it stores nothing and consults nothing from earlier runs, so repeating it cannot duplicate
output or flip a result. The same plan always gives the same output (violations are
de-duplicated and sorted) and the same exit code. The logical identity of one finding is
SHA-256(canonicalized plan JSON) + the Terraform resource address; this script does not compute,
print or persist that key (see DESIGN_NOTES.md).

Known limitation (follows the rules above, deliberately unchanged): provider `default_tags` only
appear in `tags_all`, and for a resource being created `tags_all` is often "known after apply",
so it is absent from `change.after` (it is listed in `change.after_unknown`). The check then falls
back to `tags`, so a resource whose landlord_account_id comes only from `default_tags` can be
reported as missing the tag at plan time. Setting the tag on the resource, or checking a plan in
which `tags_all` is already known, avoids it.
"""
import json
import sys

REQUIRED_TAG = "landlord_account_id"
CHECKED_ACTIONS = frozenset({"create", "update"})


def _is_taggable_change(change: dict) -> bool:
    """True if this resource is being created/updated and can carry tags."""
    actions = change.get("actions")
    if not isinstance(actions, list):
        raise ValueError("`change.actions` must be a list")
    if CHECKED_ACTIONS.isdisjoint(actions):
        return False
    after = change.get("after")
    return isinstance(after, dict) and "tags" in after


def _has_required_tag(after: dict) -> bool:
    # provider default_tags only appear in tags_all, so it wins whenever it is present.
    tags = after["tags_all"] if "tags_all" in after else after["tags"]
    if not isinstance(tags, dict):  # null, or anything else: no usable tags
        return False
    value = tags.get(REQUIRED_TAG)
    return isinstance(value, str) and bool(value.strip())


def find_violations(plan: dict) -> tuple[int, list[str]]:
    """
    Returns (number of resources checked, sorted unique addresses missing landlord_account_id).
    Raises ValueError if the plan is not shaped like `terraform show -json` output.
    """
    if not isinstance(plan, dict):
        raise ValueError("not a Terraform plan: top level is not an object")
    if "resource_changes" not in plan:
        # `terraform show -json` omits the key when the plan changes nothing. That is a valid
        # plan with nothing to check, but only if it is recognisably a plan (format_version).
        if not isinstance(plan.get("format_version"), str):
            raise ValueError("not a Terraform plan: no `format_version` or `resource_changes`")
        return 0, []
    if not isinstance(plan["resource_changes"], list):
        raise ValueError("not a Terraform plan: `resource_changes` is not a list")

    checked = 0
    missing = set()
    for index, entry in enumerate(plan["resource_changes"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("change"), dict):
            raise ValueError(f"resource_changes[{index}] has no `change` object")
        change = entry["change"]
        if not _is_taggable_change(change):
            continue
        address = entry.get("address")
        if not isinstance(address, str) or not address:
            raise ValueError(f"resource_changes[{index}] has no `address`")
        checked += 1
        if not _has_required_tag(change["after"]):
            missing.add(address)
    return checked, sorted(missing)


def check_plan(plan_path: str) -> int:
    """
    Returns an exit code: 0 if every taggable resource being created/changed has a non-blank
    `landlord_account_id`, non-zero otherwise.
    """
    try:
        with open(plan_path, "rb") as f:
            raw = f.read()
        plan = json.loads(raw)
        checked, missing = find_violations(plan)
    except (OSError, ValueError) as e:  # JSONDecodeError is a ValueError
        print(f"ERROR: cannot check {plan_path}: {e}", file=sys.stderr)
        return 2

    if missing:
        print(f"FAIL: {len(missing)} of {checked} checked resource(s) missing {REQUIRED_TAG}:")
        for address in missing:
            print(f"  - {address}")
        return 1
    print(f"OK: {checked} checked resource(s), all have {REQUIRED_TAG}")
    return 0


USAGE = "usage: python scripts/cost_tag_check.py <plan.json>"


def main(argv: list[str]) -> int:
    """argv excludes the program name. Exactly one argument (the plan path) is required."""
    if len(argv) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    return check_plan(argv[0])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
