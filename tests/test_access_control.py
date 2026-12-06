"""
Tests for can_access_screening_report().

Uses the seed-data fixtures from conftest.py. Seed layout:
    la-001: prop-001 (ten-001 / rep-001), prop-003 (ten-003 / rep-003)     manager pm-001
    la-002: prop-002 (ten-002 / rep-002)                                    manager pm-002
"""
from dataclasses import replace

import pytest

from app.access_control import can_access_screening_report


def _by_id(items, item_id):
    return next(i for i in items if i.id == item_id)


@pytest.fixture
def check(property_managers, properties, tenants, screening_reports):
    """check("pm-001", "rep-002") -> bool, using the seed data."""

    def _check(manager_id, report_id, *, props=None, tens=None):
        return can_access_screening_report(
            _by_id(property_managers, manager_id),
            _by_id(screening_reports, report_id),
            properties=properties if props is None else props,
            tenants=tenants if tens is None else tens,
        )

    return _check


# --- the two required cases -------------------------------------------------------------------


def test_manager_denied_other_landlords_report(check):
    # pm-001 is scoped to la-001; rep-002 belongs to la-002's tenant.
    assert check("pm-001", "rep-002") is False


def test_manager_allowed_own_landlords_report(check):
    assert check("pm-001", "rep-001") is True


# --- landlord boundary ------------------------------------------------------------------------


def test_manager_allowed_report_on_a_different_property_of_same_landlord(check):
    # rep-003 is on prop-003, not prop-001, but both belong to la-001.
    assert check("pm-001", "rep-003") is True


def test_cross_landlord_denied_in_both_directions(check):
    assert check("pm-002", "rep-001") is False
    assert check("pm-002", "rep-003") is False
    assert check("pm-002", "rep-002") is True


@pytest.mark.parametrize(
    "manager_id, report_id, expected",
    [
        ("pm-001", "rep-001", True),
        ("pm-001", "rep-002", False),
        ("pm-001", "rep-003", True),
        ("pm-002", "rep-001", False),
        ("pm-002", "rep-002", True),
        ("pm-002", "rep-003", False),
    ],
)
def test_full_seed_matrix(check, manager_id, report_id, expected):
    assert check(manager_id, report_id) is expected


# --- fail closed when relationships cannot be resolved ---------------------------------------


def test_denied_when_tenant_not_found(check, tenants):
    assert check("pm-001", "rep-001", tens=[t for t in tenants if t.id != "ten-001"]) is False
    assert check("pm-001", "rep-001", tens=[]) is False


def test_denied_when_property_not_found(check, properties):
    assert check("pm-001", "rep-001", props=[p for p in properties if p.id != "prop-001"]) is False
    assert check("pm-001", "rep-001", props=[]) is False


def test_denied_when_report_points_at_unknown_tenant(
    property_managers, properties, tenants, screening_reports
):
    orphan = replace(_by_id(screening_reports, "rep-001"), tenant_id="ten-999")
    actor = _by_id(property_managers, "pm-001")
    assert can_access_screening_report(actor, orphan, properties=properties, tenants=tenants) is False


def test_denied_when_tenant_points_at_unknown_property(
    property_managers, properties, tenants, screening_reports
):
    moved = [replace(t, property_id="prop-999") if t.id == "ten-001" else t for t in tenants]
    actor = _by_id(property_managers, "pm-001")
    report = _by_id(screening_reports, "rep-001")
    assert can_access_screening_report(actor, report, properties=properties, tenants=moved) is False


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_denied_when_manager_account_is_blank(check, property_managers, properties, tenants, screening_reports, blank):
    actor = replace(_by_id(property_managers, "pm-001"), landlord_account_id=blank)
    report = _by_id(screening_reports, "rep-001")
    assert can_access_screening_report(actor, report, properties=properties, tenants=tenants) is False


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_blank_account_ids_never_match_each_other(
    property_managers, properties, tenants, screening_reports, blank
):
    # Manager and property both have a blank account: "" == "" must not grant access.
    actor = replace(_by_id(property_managers, "pm-001"), landlord_account_id=blank)
    props = [replace(p, landlord_account_id=blank) if p.id == "prop-001" else p for p in properties]
    report = _by_id(screening_reports, "rep-001")
    assert can_access_screening_report(actor, report, properties=props, tenants=tenants) is False


def test_denied_when_property_account_is_blank(
    property_managers, properties, tenants, screening_reports
):
    props = [replace(p, landlord_account_id="") if p.id == "prop-001" else p for p in properties]
    actor = _by_id(property_managers, "pm-001")
    report = _by_id(screening_reports, "rep-001")
    assert can_access_screening_report(actor, report, properties=props, tenants=tenants) is False


def test_denied_when_tenant_id_is_ambiguous(check, tenants):
    # Same tenant id listed twice, once pointing at the other landlord's property.
    clash = tenants + [replace(tenants[0], property_id="prop-002")]
    assert check("pm-001", "rep-001", tens=clash) is False
    assert check("pm-002", "rep-001", tens=clash) is False


def test_denied_when_property_id_is_ambiguous(check, properties):
    clash = properties + [replace(properties[0], landlord_account_id="la-002")]
    assert check("pm-001", "rep-001", props=clash) is False
    assert check("pm-002", "rep-001", props=clash) is False


# --- the decision follows the account chain, not ids that merely look related ----------------


def test_tenant_reassigned_to_other_landlord_follows_current_property(
    property_managers, properties, tenants, screening_reports
):
    # ten-001 moves to prop-002 (la-002): access follows the tenant's current account.
    moved = [replace(t, property_id="prop-002") if t.id == "ten-001" else t for t in tenants]
    report = _by_id(screening_reports, "rep-001")
    old = _by_id(property_managers, "pm-001")
    new = _by_id(property_managers, "pm-002")
    assert can_access_screening_report(old, report, properties=properties, tenants=moved) is False
    assert can_access_screening_report(new, report, properties=properties, tenants=moved) is True


def test_function_does_not_mutate_inputs(check, properties, tenants):
    props_before, tens_before = list(properties), list(tenants)
    check("pm-001", "rep-001")
    assert properties == props_before
    assert tenants == tens_before


# --- malformed input fails closed instead of raising -----------------------------------------------


@pytest.fixture
def ok_args(property_managers, properties, tenants, screening_reports):
    """A valid call (pm-001 / rep-001) whose pieces each test breaks one at a time."""
    return {
        "actor": _by_id(property_managers, "pm-001"),
        "report": _by_id(screening_reports, "rep-001"),
        "properties": properties,
        "tenants": tenants,
    }


def call(args):
    return can_access_screening_report(
        args["actor"], args["report"], properties=args["properties"], tenants=args["tenants"]
    )


def test_the_unbroken_call_is_allowed(ok_args):
    # Guards the tests below: they must fail because of the broken piece, not the setup.
    assert call(ok_args) is True


@pytest.mark.parametrize("bad_actor", [None, object(), "pm-001", 7, {}])
def test_none_or_invalid_actor_is_denied(ok_args, bad_actor):
    ok_args["actor"] = bad_actor
    assert call(ok_args) is False


@pytest.mark.parametrize("bad_report", [None, object(), "rep-001", 7, {}])
def test_none_or_invalid_report_is_denied(ok_args, bad_report):
    ok_args["report"] = bad_report
    assert call(ok_args) is False


@pytest.mark.parametrize("key", ["tenants", "properties"])
@pytest.mark.parametrize("bad_collection", [None, "ten-001", 7, {"ten-001": 1}, object(), iter([])])
def test_invalid_collections_are_denied(ok_args, key, bad_collection):
    ok_args[key] = bad_collection
    assert call(ok_args) is False


@pytest.mark.parametrize("key", ["tenants", "properties"])
def test_empty_collections_are_denied(ok_args, key):
    ok_args[key] = []
    assert call(ok_args) is False


@pytest.mark.parametrize("key", ["tenants", "properties"])
@pytest.mark.parametrize("junk", [None, object(), "ten-001", 7])
def test_collections_containing_only_junk_are_denied(ok_args, key, junk):
    ok_args[key] = [junk]
    assert call(ok_args) is False


@pytest.mark.parametrize("key", ["tenants", "properties"])
def test_junk_entries_are_ignored_without_hiding_the_real_record(ok_args, key):
    ok_args[key] = [None, object(), *ok_args[key]]
    assert call(ok_args) is True


@pytest.mark.parametrize("key", ["tenants", "properties"])
def test_tuple_and_set_collections_are_accepted(ok_args, key):
    ok_args[key] = tuple(ok_args[key])
    assert call(ok_args) is True
    ok_args[key] = set(ok_args[key])
    assert call(ok_args) is True


@pytest.mark.parametrize("bad_id", [None, "", "  ", 7, ["ten-001"]])
def test_report_with_invalid_tenant_id_is_denied(ok_args, bad_id):
    ok_args["report"] = replace(ok_args["report"], tenant_id=bad_id)
    assert call(ok_args) is False


@pytest.mark.parametrize("bad_id", [None, "", "  ", 7, ["prop-001"]])
def test_tenant_with_invalid_property_id_is_denied(ok_args, bad_id):
    ok_args["tenants"] = [replace(t, property_id=bad_id) if t.id == "ten-001" else t for t in ok_args["tenants"]]
    assert call(ok_args) is False


@pytest.mark.parametrize("bad_account", [7, ["la-001"], {"id": "la-001"}])
def test_non_string_account_ids_are_denied(ok_args, bad_account):
    ok_args["actor"] = replace(ok_args["actor"], landlord_account_id=bad_account)
    assert call(ok_args) is False
    ok_args["actor"] = replace(ok_args["actor"], landlord_account_id="la-001")
    ok_args["properties"] = [
        replace(p, landlord_account_id=bad_account) if p.id == "prop-001" else p for p in ok_args["properties"]
    ]
    assert call(ok_args) is False


def test_malformed_input_never_raises(ok_args):
    for actor in (None, object()):
        for coll in (None, [None], object()):
            can_access_screening_report(actor, None, properties=coll, tenants=coll)


def test_authorization_rule_is_unchanged_by_the_hardening(check):
    # Same decisions as the original seed matrix: landlord account is the only boundary.
    assert [check(m, r) for m in ("pm-001", "pm-002") for r in ("rep-001", "rep-002", "rep-003")] == [
        True, False, True, False, True, False,
    ]
