"""
B2, part 1 — can_access_screening_report().

A ScreeningReport belongs to a Tenant, a Tenant belongs to a Property, and a Property belongs to
a LandlordAccount. A PropertyManager is scoped to exactly one LandlordAccount.

The LandlordAccount is the boundary that gates access. The property is only a stepping stone
used to find the account; a manager may see reports for every property under their own account.
"""
from typing import Iterable, Optional, TypeVar

from app.models import PropertyManager, ScreeningReport, Property, Tenant

T = TypeVar("T", Tenant, Property)


def _is_blank(value: object) -> bool:
    return not isinstance(value, str) or not value.strip()


_COLLECTIONS = (list, tuple, set, frozenset)


def _resolve_unique(records: Iterable[T], record_id: object) -> Optional[T]:
    """
    Return the one record with this id, or None if it is missing, blank or ambiguous.

    Anything that is not a plain collection (None, a string, a dict, a one-shot iterator) cannot
    be trusted to be the full set of known records, so it resolves nothing. Entries that have no
    `id` (None, wrong type) simply never match.
    """
    if _is_blank(record_id) or not isinstance(records, _COLLECTIONS):
        return None
    matches = [r for r in records if getattr(r, "id", None) == record_id]
    return matches[0] if len(matches) == 1 else None


def can_access_screening_report(
    actor: PropertyManager,
    report: ScreeningReport,
    *,
    properties: list[Property],
    tenants: list[Tenant],
) -> bool:
    """
    actor: the PropertyManager requesting access
    report: the ScreeningReport they're trying to view
    properties: all known Property records
    tenants: all known Tenant records

    Return True if actor may view report, False otherwise. Fail closed — if anything needed to
    make this determination is missing (tenant not found, property not found), return False.

    Flow: report.tenant_id -> Tenant -> Tenant.property_id -> Property ->
    Property.landlord_account_id, which must equal actor.landlord_account_id.

    Never raises for malformed input: a missing actor or report, a collection that is not a
    list/tuple/set, or records without the expected attributes all mean "cannot be established",
    so the answer is False.
    """
    # The manager must be scoped to a real landlord account, or nothing can match.
    actor_account = getattr(actor, "landlord_account_id", None)
    if _is_blank(actor_account):
        return False

    tenant = _resolve_unique(tenants, getattr(report, "tenant_id", None))
    if tenant is None:
        return False

    prop = _resolve_unique(properties, getattr(tenant, "property_id", None))
    if prop is None:
        return False

    property_account = getattr(prop, "landlord_account_id", None)
    if _is_blank(property_account):
        return False

    return property_account == actor_account
