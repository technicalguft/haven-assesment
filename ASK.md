# ASK.md

Fill this in before you write any B2 code.

List up to five questions you would ask the product owner about B2 (the access check and the
cost-tagging check). Next to each one, write the assumption you'll build on until you get an
answer.

| # | Question | Assumption I'll make |
|---|---|---|
| 1 | When a tenant moves to a property under a different landlord account, which account may view the tenant's existing screening report? | Access follows the tenant's current property. The check looks up the tenant's `property_id` in the property records it is given and compares that property's landlord account with the manager's account. The report therefore moves with the tenant, and the previous account loses access as soon as the records show the move. The code keeps no transfer history and caches nothing. |
| 2 | After a tenant has left, or a report has become old, should the landlord account that originally screened the tenant keep access to it? | No. The models have no timestamp and no "screened by" link, so history cannot be expressed. A manager can view a report only while the tenant's current property belongs to their account, and old reports follow the same rule. Retention or audit access would need a separate, explicitly authorised path, which I have not built. |
| 3 | If a report's tenant or property cannot be found, or the records are ambiguous, should access be denied silently, raise an error, or alert someone? | Deny, silently. `can_access_screening_report` returns `False` when the tenant or property is not found, when an ID is blank or not a string, when the same tenant or property ID appears more than once, and when the manager's or property's account ID is blank. It also returns `False`, without raising, for malformed input such as a missing actor or report, or a collection that is not a list, tuple or set. It receives a single manager object, so it cannot tell a known manager from an unknown one; it only checks that the manager's account ID matches. The interface returns a boolean, so there is no error or alert. |
| 4 | Is `landlord_account_id` the only required cost tag, and what counts as a valid value for it? | It is the only required tag. A value is valid when it is a string that is not blank after trimming whitespace, and the key must match exactly (case-sensitive). A missing key, `null`, an empty or whitespace-only string, a number or an object all count as missing. `tenant_id` and `property_id` never substitute for it, and `tenant_id` is not checked at all. The value is not compared with a list of known accounts, because a plan carries no account data. |
| 5 | Which Terraform plan actions must be checked for the tag, and how should resources that cannot carry tags be treated? | `create` and `update` are checked, which includes a replace (`["delete", "create"]`); `no-op`, `read` and a pure `delete` are skipped. Only resources whose `change.after` has a `tags` key (its value may be `null` or `{}`) are checked; the rest, such as lifecycle configurations, are ignored. Effective tags come from `tags_all` when that key is present and from `tags` otherwise. A plan that has a `format_version` but no `resource_changes` (Terraform omits it when nothing changes) passes; a file that is unreadable or is not a plan exits with code 2. Known limitation: when `tags_all` is unknown at plan time, `tags` is used, so a tag supplied only by provider `default_tags` can be reported as missing (see `DESIGN_NOTES.md`). |

## Notes

- Questions 1–3 shape `app/access_control.py`. Questions 4–5 shape `scripts/cost_tag_check.py`.
- The repo does not define a separate B1 brief. These five questions are the ones prepared as the
  B1 questions, written in the format this file asks for: five rows, one question per row.
- The assumptions describe what the code does today, and will change if the product owner answers
  differently.
