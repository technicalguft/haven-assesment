"""
Tests for scripts/cost_tag_check.py.

The real fixtures/plan.json is only ever read. Variations are built as in-memory dicts and, where
a file is needed, written to pytest's tmp_path.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.cost_tag_check import check_plan, find_violations, main

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "plan.json"

# Expected verdict for every entry in fixtures/plan.json.
FIXTURE_FAIL = {
    "aws_s3_bucket.listing_media",  # only a tenant_id tag
    "aws_lambda_function.mls_feed_sync",  # tags == {}
    "aws_s3_bucket.scratch",  # tags is null
}
FIXTURE_PASS = {
    "aws_s3_bucket.landlord_media[0]",  # create, tagged
    "aws_lambda_function.screening_report_export",  # update, tagged
    "aws_lambda_function.report_worker",  # replace ["delete","create"], tagged
    "aws_s3_bucket.audit_logs",  # tags empty but tags_all carries the tag
}
FIXTURE_SKIPPED = {
    "aws_s3_bucket_lifecycle_configuration.listing_media_archive",  # no `tags` key
    "aws_lambda_function.legacy_exporter",  # pure delete
    "aws_lambda_function.notifier",  # no-op (even though its tags are empty)
}


@pytest.fixture
def plan():
    """A private, mutable copy of the fixture."""
    return json.loads(FIXTURE.read_text())


def write(tmp_path, plan_dict, name="plan.json"):
    path = tmp_path / name
    path.write_text(json.dumps(plan_dict))
    return str(path)


def resource(address, actions, after, rtype="aws_s3_bucket"):
    return {"address": address, "type": rtype, "change": {"actions": actions, "after": after}}


def violations(*entries):
    return find_violations({"resource_changes": list(entries)})[1]


# --- 1. happy path against the real fixture ----------------------------------------------------


def test_fixture_flags_exactly_the_untagged_resources(plan):
    checked, missing = find_violations(plan)
    assert set(missing) == FIXTURE_FAIL
    assert checked == len(FIXTURE_FAIL) + len(FIXTURE_PASS)


def test_fixture_expectations_cover_every_entry(plan):
    addresses = {r["address"] for r in plan["resource_changes"]}
    assert addresses == FIXTURE_FAIL | FIXTURE_PASS | FIXTURE_SKIPPED


def test_check_plan_on_fixture_fails_and_names_each_resource(capsys):
    assert check_plan(str(FIXTURE)) == 1
    out = capsys.readouterr().out
    for address in FIXTURE_FAIL:
        assert f"  - {address}" in out
    for address in FIXTURE_PASS | FIXTURE_SKIPPED:
        assert address not in out


def test_script_runs_from_command_line():
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "cost_tag_check.py"), str(FIXTURE)],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1
    assert "aws_s3_bucket.scratch" in done.stdout


# --- command line usage ------------------------------------------------------------------------


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "cost_tag_check.py"), *args],
        capture_output=True,
        text=True,
    )


def test_cli_without_argument_prints_usage_and_exits_2():
    done = run_cli()
    assert done.returncode == 2
    assert "usage:" in done.stderr
    assert "cost_tag_check.py <plan.json>" in done.stderr
    assert "Traceback" not in done.stderr
    assert done.stdout == ""


def test_cli_with_too_many_arguments_prints_usage_and_exits_2():
    done = run_cli(str(FIXTURE), "extra")
    assert done.returncode == 2
    assert "usage:" in done.stderr
    assert "Traceback" not in done.stderr


def test_main_handles_arguments_without_touching_the_process(capsys):
    assert main([]) == 2
    assert "usage:" in capsys.readouterr().err
    assert main([str(FIXTURE)]) == 1


# --- 2. idempotency / repeatability ------------------------------------------------------------


def test_repeated_runs_give_identical_output_and_exit_code(capsys):
    first_code = check_plan(str(FIXTURE))
    first = capsys.readouterr()
    second_code = check_plan(str(FIXTURE))
    second = capsys.readouterr()
    assert first_code == second_code == 1
    assert first.out == second.out
    assert first.err == second.err == ""


def test_each_violation_is_reported_once(capsys):
    check_plan(str(FIXTURE))
    lines = [l for l in capsys.readouterr().out.splitlines() if l.startswith("  - ")]
    assert len(lines) == len(set(lines)) == len(FIXTURE_FAIL)
    assert lines == sorted(lines)


def test_fixture_file_is_never_modified():
    before = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    check_plan(str(FIXTURE))
    check_plan(str(FIXTURE))
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == before


def test_output_depends_only_on_plan_content_not_on_where_it_lives(capsys, tmp_path, plan):
    check_plan(str(FIXTURE))
    out = capsys.readouterr().out
    assert "sha256" not in out  # the checker is stateless and computes no identity key
    # A copy with identical bytes at another path gives identical output; a changed plan does not.
    same = tmp_path / "same.json"
    same.write_bytes(FIXTURE.read_bytes())
    check_plan(str(same))
    assert capsys.readouterr().out == out
    for r in plan["resource_changes"]:
        if r["address"] == "aws_s3_bucket.scratch":
            r["change"]["after"]["tags"] = {"landlord_account_id": "la-001"}
    check_plan(write(tmp_path, plan, "changed.json"))
    assert capsys.readouterr().out != out


# --- 3. an extra resource added to a modified copy of the fixture ------------------------------


def test_untagged_resource_added_to_copy_is_flagged(plan, tmp_path, capsys):
    plan["resource_changes"].append(
        resource("aws_s3_bucket.brand_new", ["create"], {"bucket": "x", "tags": {"env": "dev"}})
    )
    assert check_plan(write(tmp_path, plan)) == 1
    out = capsys.readouterr().out
    assert "  - aws_s3_bucket.brand_new" in out
    assert f"{len(FIXTURE_FAIL) + 1} of" in out


def test_tagged_resource_added_to_copy_does_not_change_the_verdict(plan):
    plan["resource_changes"].append(
        resource("aws_s3_bucket.brand_new", ["create"], {"tags": {"landlord_account_id": "la-001"}})
    )
    _, missing = find_violations(plan)
    assert set(missing) == FIXTURE_FAIL


def test_plan_passes_once_every_violation_is_fixed(plan, tmp_path, capsys):
    for r in plan["resource_changes"]:
        if r["address"] in FIXTURE_FAIL:
            r["change"]["after"]["tags"] = {"landlord_account_id": "la-001"}
    assert check_plan(write(tmp_path, plan)) == 0
    assert "OK:" in capsys.readouterr().out


def test_modifying_a_copy_leaves_the_original_untouched(plan):
    original = json.loads(FIXTURE.read_text())
    assert plan == original
    plan["resource_changes"].clear()
    assert json.loads(FIXTURE.read_text()) == original


def test_no_resource_addresses_are_special_cased():
    # Same shapes under arbitrary names behave the same way.
    assert violations(resource("zzz.one", ["create"], {"tags": {}})) == ["zzz.one"]
    assert violations(resource("zzz.one", ["create"], {"tags": {"landlord_account_id": "la-9"}})) == []


# --- action selection ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "actions, checked",
    [
        (["create"], True),
        (["update"], True),
        (["delete", "create"], True),  # replace
        (["create", "delete"], True),  # replace, create-before-destroy
        (["no-op"], False),
        (["read"], False),
        (["delete"], False),
        ([], False),
    ],
)
def test_only_create_and_update_are_checked(actions, checked):
    untagged = resource("a.b", actions, {"tags": {}})
    assert (violations(untagged) == ["a.b"]) is checked


# --- taggability --------------------------------------------------------------------------------


@pytest.mark.parametrize("tags", [None, {}, {"env": "dev"}])
def test_resource_with_a_tags_key_is_taggable_whatever_its_value(tags):
    assert violations(resource("a.b", ["create"], {"tags": tags})) == ["a.b"]


def test_resource_without_a_tags_key_is_not_flagged():
    assert violations(resource("a.b", ["create"], {"bucket": "x"})) == []


def test_resource_with_null_after_is_not_flagged():
    assert violations(resource("a.b", ["create"], None)) == []


def test_tags_all_alone_without_tags_key_is_not_taggable():
    assert violations(resource("a.b", ["create"], {"tags_all": {}})) == []


# --- effective tags: tags_all wins when present --------------------------------------------------


def test_tags_all_is_used_when_present():
    ok = {"tags": {}, "tags_all": {"landlord_account_id": "la-001"}}
    assert violations(resource("a.b", ["create"], ok)) == []


def test_tags_all_takes_precedence_over_tags():
    # The tag is on `tags` but the effective set (`tags_all`) lacks it.
    after = {"tags": {"landlord_account_id": "la-001"}, "tags_all": {"managed_by": "terraform"}}
    assert violations(resource("a.b", ["create"], after)) == ["a.b"]


def test_null_tags_all_means_no_tags():
    after = {"tags": {"landlord_account_id": "la-001"}, "tags_all": None}
    assert violations(resource("a.b", ["create"], after)) == ["a.b"]


def test_tags_is_used_when_tags_all_is_absent():
    after = {"tags": {"landlord_account_id": "la-001"}}
    assert violations(resource("a.b", ["create"], after)) == []


def test_known_limitation_unknown_tags_all_falls_back_to_tags():
    # Documents (does not endorse) the specified rule. When tags_all is "known after apply" it is
    # absent from `after` (listed in `after_unknown`), so `tags` is used. A tag that would only
    # arrive through provider default_tags is therefore reported as missing at plan time.
    entry = resource("a.b", ["create"], {"tags": {}})
    entry["change"]["after_unknown"] = {"tags_all": True}
    assert violations(entry) == ["a.b"]
    entry = resource("a.b", ["create"], {"tags": {"landlord_account_id": "la-001"}})
    entry["change"]["after_unknown"] = {"tags_all": True}
    assert violations(entry) == []


# --- tag value rules ----------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["", "   ", "\t\n", None, 0, 7, ["la-001"], {"id": "la-001"}])
def test_blank_or_non_string_value_is_a_violation(value):
    assert violations(resource("a.b", ["create"], {"tags": {"landlord_account_id": value}})) == ["a.b"]


def test_key_must_match_exactly():
    after = {"tags": {"Landlord_Account_Id": "la-001", "landlord-account-id": "la-001"}}
    assert violations(resource("a.b", ["create"], after)) == ["a.b"]


def test_value_is_not_checked_against_known_accounts():
    after = {"tags": {"landlord_account_id": "anything-non-blank"}}
    assert violations(resource("a.b", ["create"], after)) == []


# --- tenant_id is irrelevant ---------------------------------------------------------------------


def test_tenant_id_alone_does_not_satisfy_the_check():
    assert violations(resource("a.b", ["create"], {"tags": {"tenant_id": "ten-001"}})) == ["a.b"]


def test_landlord_account_id_without_tenant_id_passes():
    assert violations(resource("a.b", ["create"], {"tags": {"landlord_account_id": "la-001"}})) == []


def test_tenant_id_is_neither_required_nor_validated():
    after = {"tags": {"landlord_account_id": "la-001", "tenant_id": ""}}
    assert violations(resource("a.b", ["create"], after)) == []


# --- unreadable / invalid input -----------------------------------------------------------------


def test_missing_file_exits_2(tmp_path, capsys):
    assert check_plan(str(tmp_path / "nope.json")) == 2
    assert "ERROR" in capsys.readouterr().err


def test_invalid_json_exits_2(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert check_plan(str(bad)) == 2
    assert "ERROR" in capsys.readouterr().err


@pytest.mark.parametrize(
    "doc",
    [[], {}, {"unrelated": True}, {"format_version": 1.2}, {"resource_changes": {}}, {"format_version": "1.2", "resource_changes": None}],
)
def test_not_a_plan_exits_2(tmp_path, doc):
    assert check_plan(write(tmp_path, doc)) == 2


def test_plan_without_resource_changes_key_is_a_valid_no_change_plan(tmp_path, capsys):
    # terraform show -json omits resource_changes entirely when nothing changes.
    assert check_plan(write(tmp_path, {"format_version": "1.2", "terraform_version": "1.9.0"})) == 0
    assert "OK: 0 checked" in capsys.readouterr().out


def test_malformed_entry_exits_2_instead_of_being_skipped(tmp_path):
    doc = {"resource_changes": [{"address": "a.b", "change": {"actions": "create", "after": {"tags": {}}}}]}
    assert check_plan(write(tmp_path, doc)) == 2


def test_empty_resource_changes_passes(tmp_path, capsys):
    assert check_plan(write(tmp_path, {"resource_changes": []})) == 0
    assert "OK: 0 checked" in capsys.readouterr().out
