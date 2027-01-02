"""
MCP tools for the areas a person configures outside a single record:
lists, roles, escalations, safety, organizations, sites, companies,
classifications, and failure codes.
"""

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from backend.mcp_server.context import get_db_session, resolve_effective_actor
from backend.routers.classifications import (
    ClassificationCreate,
    ClassificationUpdate,
    create_classification,
    delete_classification,
    list_classifications,
    update_classification,
)
from backend.routers.escalations import (
    EscalationCreateInput,
    EscalationUpdateInput,
    create_escalation,
    delete_escalation,
    get_escalation,
    list_escalations,
    update_escalation,
)
from backend.routers.failures import (
    FailureDescriptionIn,
    FailureNodeIn,
    get_failure_nodes,
    post_failure_node,
    put_failure_code,
    remove_failure_code,
    remove_failure_node,
)
from backend.routers.lists import delete_list, get_list, list_lists, publish_list, save_draft
from backend.routers.lists import ListDraftRequest
from backend.routers.organizations import (
    CompanyMasterCreate,
    CompanyMasterUpdate,
    CompanySetCreate,
    CompanySetUpdate,
    OrganizationCreate,
    OrganizationUpdate,
    SiteCreate,
    SiteUpdate,
    create_company_master,
    create_company_set,
    create_organization,
    create_site,
    delete_company_master,
    delete_company_set,
    delete_organization,
    delete_site,
    list_company_masters,
    list_company_sets,
    list_organizations,
    update_company_master,
    update_company_set,
    update_organization,
    update_site,
)
from backend.routers.organizations import list_all_sites
from backend.routers.roles import (
    RoleCreate,
    RolePeopleAdd,
    RoleUpdate,
    add_role_people,
    create_role,
    delete_role,
    get_role,
    list_people_without_role,
    list_role_history,
    list_role_people,
    list_roles,
    remove_role_person,
    update_role,
)
from backend.routers.safety import (
    HazardUpdate,
    HazardWrite,
    SafetyPlanUpdate,
    SafetyPlanWrite,
    create_hazard,
    create_safety_plan,
    delete_hazard,
    delete_safety_plan,
    get_safety_plan,
    list_hazards,
    list_safety_plans,
    update_hazard,
    update_safety_plan,
)


def _actor_id(db, on_behalf_of: Optional[str] = None) -> str:
    return resolve_effective_actor(db, on_behalf_of)[0]


def _call(action) -> Dict[str, Any]:
    try:
        result = action()
    except HTTPException as exc:
        detail = exc.detail
        if isinstance(detail, dict):
            return {"success": False, "error": detail.get("message") or str(detail), "detail": detail}
        return {"success": False, "error": str(detail)}
    if result is None:
        return {"success": True}
    if isinstance(result, list):
        return {"success": True, "count": len(result), "items": result}
    if isinstance(result, dict):
        return {"success": True, **result}
    return {"success": True, "result": result}


def lists_list() -> Dict[str, Any]:
    """List option lists and checklists."""
    with get_db_session() as db:
        return _call(lambda: list_lists(db=db))


def lists_get(list_key: str) -> Dict[str, Any]:
    """Open one list, including its draft."""
    with get_db_session() as db:
        return _call(lambda: get_list(list_key, db=db))


def lists_save(
    list_key: str,
    items: List[Any],
    kind: str = "options",
    description: str = "",
) -> Dict[str, Any]:
    """
    Create or edit the draft of a list. Items are option labels, or checklist
    objects with label, value, and required.
    """
    with get_db_session() as db:
        payload = ListDraftRequest(list_key=list_key, kind=kind, description=description, items=items)
        return _call(lambda: save_draft(payload, db=db))


def lists_publish(list_key: str) -> Dict[str, Any]:
    """Publish the current draft of a list."""
    with get_db_session() as db:
        return _call(lambda: publish_list(list_key, db=db))


def lists_delete(list_key: str) -> Dict[str, Any]:
    """Delete a list that is not used by a field or a form."""
    with get_db_session() as db:
        return _call(lambda: delete_list(list_key, db=db))


def roles_list(search: Optional[str] = None) -> Dict[str, Any]:
    """List workflow roles. Search also finds the roles a person is in."""
    with get_db_session() as db:
        return _call(lambda: list_roles(search=search, role_type=None, db=db))


def roles_get(role_id: str) -> Dict[str, Any]:
    """Open one role."""
    with get_db_session() as db:
        return _call(lambda: get_role(role_id, db=db))


def roles_create(
    name: str,
    role_type: str,
    role_id: Optional[str] = None,
    description: Optional[str] = None,
    person_id: Optional[str] = None,
    group_name: Optional[str] = None,
    field_name: Optional[str] = None,
    email_address: Optional[str] = None,
    resolution_strategy: str = "broadcast",
    person_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Create a role. role_type is PERSON, PERSON_GROUP, DATASET_ATTRIBUTE, or EMAIL_ADDRESS.
    A PERSON role holds one or many people. Pass them in person_ids. Each active person in it gets the task.
    """
    with get_db_session() as db:
        payload = RoleCreate(
            id=role_id,
            name=name,
            description=description,
            role_type=role_type,
            person_id=person_id,
            person_ids=person_ids,
            group_name=group_name,
            field_name=field_name,
            email_address=email_address,
            resolution_strategy=resolution_strategy,
        )
        return _call(lambda: create_role(payload, who=lambda: _actor_id(db), db=db))


def roles_update(role_id: str, name: Optional[str] = None, description: Optional[str] = None) -> Dict[str, Any]:
    """Change a role's name or description."""
    with get_db_session() as db:
        payload = RoleUpdate(name=name, description=description)
        return _call(lambda: update_role(role_id, payload, who=lambda: _actor_id(db), db=db))


def roles_delete(role_id: str) -> Dict[str, Any]:
    """Delete a role."""
    with get_db_session() as db:
        return _call(lambda: delete_role(role_id, who=lambda: _actor_id(db), db=db))


def roles_people_list(role_id: str) -> Dict[str, Any]:
    """List who is in a role, and how many open tasks each person holds from it."""
    with get_db_session() as db:
        return _call(lambda: list_role_people(role_id, db=db))


def roles_people_add(role_id: str, person_ids: List[str], on_behalf_of: Optional[str] = None) -> Dict[str, Any]:
    """
    Put people in a PERSON role. They get its tasks from now on. Tasks that are already open do not change.
    """
    with get_db_session() as db:
        payload = RolePeopleAdd(person_ids=person_ids)
        return _call(lambda: add_role_people(role_id, payload, who=lambda: _actor_id(db, on_behalf_of), db=db))


def roles_people_remove(role_id: str, person_id: str, on_behalf_of: Optional[str] = None) -> Dict[str, Any]:
    """
    Take one person out of a PERSON role. The person stays in People and keeps the tasks they already hold.
    When nobody is left in a role, anyone can complete its next tasks.
    """
    with get_db_session() as db:
        return _call(lambda: remove_role_person(role_id, person_id, who=lambda: _actor_id(db, on_behalf_of), db=db))


def roles_history(role_id: str, limit: int = 50) -> Dict[str, Any]:
    """List who joined and left a role, when, and who did it, newest first."""
    with get_db_session() as db:
        return _call(lambda: list_role_history(role_id, limit=limit, offset=0, db=db))


def people_without_role(search: Optional[str] = None, limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    """List the active people who are in no role."""
    with get_db_session() as db:
        return _call(lambda: list_people_without_role(
            search=search,
            limit=limit,
            offset=offset,
            x_user_token=None,
            x_workspace_id=None,
            x_workspace_slug=None,
            db=db,
        ))


def escalations_list(entity_type: Optional[str] = None) -> Dict[str, Any]:
    """List escalation watches."""
    with get_db_session() as db:
        return _call(lambda: list_escalations(entity_type=entity_type, db=db))


def escalations_get(escalation_id: str) -> Dict[str, Any]:
    """Open one escalation."""
    with get_db_session() as db:
        return _call(lambda: get_escalation(escalation_id, db=db))


_ESCALATION_FIELDS = """
Fields the runner uses:
- schedule_cron: 5-field cron. "* * * * *" runs once a minute. "*/5 * * * *" runs every 5 minutes. The worker polls more often and runs the escalation when this cron is due.
- check_interval_seconds: minimum seconds between runs. A 1-minute watch uses 60 together with "* * * * *".
- condition_id: saved condition id. The runner evaluates it and skips the record when it does not pass. Leave it empty when the point fields are enough.
- condition_sql: stored and returned. The runner does not execute SQL.
- applies_to: "entity" for a business record, or "task_assignment" for an overdue workflow task.
- status: ACTIVE or INACTIVE.
- points: one object per watch. An entity point needs:
  reference_date_field: record date to watch, such as valid_to.
  elapsed_hours: hours added to that date. 0 means the moment the date is reached.
  filter_status: statuses that match, such as ["SUBMITTED", "APPROVED"]. Other statuses are left alone.
  condition_id: optional extra condition for this point only.
  actions: list of action objects.
    TRANSITION_WORKFLOW uses event, such as EXPIRE.
    CHANGE_STATUS uses target_status.
    SEND_NOTIFICATION uses title, message, and target_role_id.
    UPDATE_FIELD uses field_name and field_value.
    REASSIGN_TASK uses target_role_id, a role id or a person id.
Example point: {"reference_date_field": "valid_to", "elapsed_hours": 0, "filter_status": ["SUBMITTED", "APPROVED"], "actions": [{"action_type": "TRANSITION_WORKFLOW", "event": "EXPIRE"}]}.
"""


def _blank(value: Any) -> bool:
    return value is None or value == ""


def _lift_escalation_fields(
    schedule_cron: Optional[str],
    check_interval_seconds: Optional[int],
    condition_id: Optional[str],
    condition_sql: Optional[str],
    points: Optional[List[Dict[str, Any]]],
):
    """Accept schedule and condition values the caller nested inside a point."""
    for point in points or []:
        if not isinstance(point, dict):
            continue
        if _blank(schedule_cron) and not _blank(point.get("schedule_cron")):
            schedule_cron = point.get("schedule_cron")
        if check_interval_seconds is None and point.get("check_interval_seconds") not in (None, ""):
            check_interval_seconds = point.get("check_interval_seconds")
        if _blank(condition_id) and not _blank(point.get("condition_id")):
            condition_id = point.get("condition_id")
        if _blank(condition_sql) and not _blank(point.get("condition_sql")):
            condition_sql = point.get("condition_sql")
    if check_interval_seconds not in (None, ""):
        check_interval_seconds = int(check_interval_seconds)
    return schedule_cron, check_interval_seconds, condition_id, condition_sql


def _with_condition_notice(result: Dict[str, Any], condition_sql: Optional[str]) -> Dict[str, Any]:
    if result.get("success") and not _blank(condition_sql):
        result["notice"] = (
            "condition_sql is saved on the escalation. The runner does not execute SQL. "
            "Use condition_id for a saved condition, and put the date, statuses, and action on points."
        )
    return result


def escalations_create(
    name: str,
    escalation_id: Optional[str] = None,
    description: str = "",
    entity_type: str = "*",
    status: str = "ACTIVE",
    applies_to: str = "entity",
    condition_id: Optional[str] = None,
    condition_sql: Optional[str] = None,
    schedule_cron: Optional[str] = None,
    check_interval_seconds: Optional[int] = None,
    points: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Create an escalation the background runner will execute."""
    with get_db_session() as db:
        try:
            schedule_cron, check_interval_seconds, condition_id, condition_sql = _lift_escalation_fields(
                schedule_cron, check_interval_seconds, condition_id, condition_sql, points
            )
        except (TypeError, ValueError):
            return {"success": False, "error": "check_interval_seconds must be a whole number of seconds"}
        payload = EscalationCreateInput(
            id=escalation_id,
            name=name,
            description=description,
            entity_type=entity_type,
            status=status,
            applies_to=applies_to,
            condition_id=condition_id,
            condition_sql=condition_sql,
            schedule_cron=schedule_cron or "*/5 * * * *",
            check_interval_seconds=check_interval_seconds if check_interval_seconds is not None else 5,
            points=points or [],
        )
        result = _call(lambda: create_escalation(payload, db=db))
        return _with_condition_notice(result, condition_sql)


def escalations_update(
    escalation_id: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    applies_to: Optional[str] = None,
    condition_id: Optional[str] = None,
    condition_sql: Optional[str] = None,
    schedule_cron: Optional[str] = None,
    check_interval_seconds: Optional[int] = None,
    points: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Change any field of an escalation, including its schedule, condition, points, and actions."""
    with get_db_session() as db:
        try:
            schedule_cron, check_interval_seconds, condition_id, condition_sql = _lift_escalation_fields(
                schedule_cron, check_interval_seconds, condition_id, condition_sql, points
            )
        except (TypeError, ValueError):
            return {"success": False, "error": "check_interval_seconds must be a whole number of seconds"}
        payload = EscalationUpdateInput(
            name=name,
            description=description,
            entity_type=entity_type,
            status=status,
            applies_to=applies_to,
            condition_id=condition_id,
            condition_sql=condition_sql,
            schedule_cron=schedule_cron,
            check_interval_seconds=check_interval_seconds,
            points=points,
        )
        result = _call(lambda: update_escalation(escalation_id, payload, db=db))
        return _with_condition_notice(result, condition_sql)


escalations_create.__doc__ = (escalations_create.__doc__ or "") + _ESCALATION_FIELDS
escalations_update.__doc__ = (escalations_update.__doc__ or "") + _ESCALATION_FIELDS


def escalations_delete(escalation_id: str) -> Dict[str, Any]:
    """Delete an escalation that was not shipped with the product."""
    with get_db_session() as db:
        return _call(lambda: delete_escalation(escalation_id, db=db))


def hazards_list(site_id: Optional[str] = None) -> Dict[str, Any]:
    """List safety hazards."""
    with get_db_session() as db:
        return _call(lambda: list_hazards(site_id=site_id, db=db))


def hazards_create(hazard_id: str, description: str, site_id: Optional[str] = None) -> Dict[str, Any]:
    """Create a safety hazard."""
    with get_db_session() as db:
        payload = HazardWrite(hazard_id=hazard_id, description=description, site_id=site_id)
        return _call(lambda: create_hazard(payload, db=db))


def hazards_update(hazard_id: str, description: Optional[str] = None, status: Optional[str] = None) -> Dict[str, Any]:
    """Change a hazard's description or status."""
    with get_db_session() as db:
        payload = HazardUpdate(description=description, status=status)
        return _call(lambda: update_hazard(hazard_id, payload, db=db))


def hazards_delete(hazard_id: str) -> Dict[str, Any]:
    """Delete a safety hazard."""
    with get_db_session() as db:
        return _call(lambda: delete_hazard(hazard_id, db=db))


def safety_plans_list(site_id: Optional[str] = None) -> Dict[str, Any]:
    """List safety plans."""
    with get_db_session() as db:
        return _call(lambda: list_safety_plans(site_id=site_id, db=db))


def safety_plans_get(safety_plan_id: str) -> Dict[str, Any]:
    """Open one safety plan."""
    with get_db_session() as db:
        return _call(lambda: get_safety_plan(safety_plan_id, db=db))


def safety_plans_create(
    safety_plan_id: str,
    site_id: str,
    description: str,
    hazard_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Create a safety plan for a site. hazard_ids are hazards already saved."""
    with get_db_session() as db:
        from backend.routers.safety import PlanHazardWrite
        hazards = [PlanHazardWrite(hazard_id=item) for item in (hazard_ids or [])]
        payload = SafetyPlanWrite(
            safety_plan_id=safety_plan_id,
            site_id=site_id,
            description=description,
            hazards=hazards,
        )
        return _call(lambda: create_safety_plan(payload, db=db))


def safety_plans_update(safety_plan_id: str, description: Optional[str] = None, status: Optional[str] = None) -> Dict[str, Any]:
    """Change a safety plan's description or status."""
    with get_db_session() as db:
        payload = SafetyPlanUpdate(description=description, status=status)
        return _call(lambda: update_safety_plan(safety_plan_id, payload, db=db))


def safety_plans_delete(safety_plan_id: str) -> Dict[str, Any]:
    """Delete a safety plan."""
    with get_db_session() as db:
        return _call(lambda: delete_safety_plan(safety_plan_id, db=db))


def company_sets_list() -> Dict[str, Any]:
    """List company sets."""
    with get_db_session() as db:
        return _call(lambda: list_company_sets(db=db))


def company_sets_create(set_id: str, description: str = "") -> Dict[str, Any]:
    """Create a company set."""
    with get_db_session() as db:
        payload = CompanySetCreate(set_id=set_id, description=description)
        return _call(lambda: create_company_set(payload, db=db))


def company_sets_update(set_id: str, description: Optional[str] = None, status: Optional[str] = None) -> Dict[str, Any]:
    """Change a company set."""
    with get_db_session() as db:
        payload = CompanySetUpdate(description=description, status=status)
        return _call(lambda: update_company_set(set_id, payload, db=db))


def company_sets_delete(set_id: str) -> Dict[str, Any]:
    """Delete a company set."""
    with get_db_session() as db:
        return _call(lambda: delete_company_set(set_id, db=db))


def companies_list(company_set_id: Optional[str] = None) -> Dict[str, Any]:
    """List companies in the company master."""
    with get_db_session() as db:
        return _call(lambda: list_company_masters(company_set_id=company_set_id, db=db))


def companies_create(company: str, company_set_id: str, name: str) -> Dict[str, Any]:
    """Create a company in a company set."""
    with get_db_session() as db:
        payload = CompanyMasterCreate(company=company, company_set_id=company_set_id, name=name)
        return _call(lambda: create_company_master(payload, db=db))


def companies_update(company_set_id: str, company: str, name: Optional[str] = None) -> Dict[str, Any]:
    """Change a company's name."""
    with get_db_session() as db:
        payload = CompanyMasterUpdate(name=name)
        return _call(lambda: update_company_master(company_set_id, company, payload, db=db))


def companies_delete(company_set_id: str, company: str) -> Dict[str, Any]:
    """Delete a company from the company master."""
    with get_db_session() as db:
        return _call(lambda: delete_company_master(company_set_id, company, db=db))


def organizations_list() -> Dict[str, Any]:
    """List organizations."""
    with get_db_session() as db:
        return _call(lambda: list_organizations(db=db))


def organizations_create(org_id: str, name: str, company_set_id: str, description: str = "") -> Dict[str, Any]:
    """Create an organization in a company set."""
    with get_db_session() as db:
        payload = OrganizationCreate(org_id=org_id, name=name, company_set_id=company_set_id, description=description)
        return _call(lambda: create_organization(payload, db=db))


def organizations_update(org_id: str, name: Optional[str] = None, description: Optional[str] = None) -> Dict[str, Any]:
    """Change an organization's name or description."""
    with get_db_session() as db:
        payload = OrganizationUpdate(name=name, description=description)
        return _call(lambda: update_organization(org_id, payload, db=db))


def organizations_delete(org_id: str) -> Dict[str, Any]:
    """Delete an organization."""
    with get_db_session() as db:
        return _call(lambda: delete_organization(org_id, db=db))


def sites_list(org_id: Optional[str] = None) -> Dict[str, Any]:
    """List sites. Pass org_id to see one organization's sites."""
    with get_db_session() as db:
        return _call(lambda: list_all_sites(org_id=org_id, db=db))


def sites_create(org_id: str, site_id: str, name: str, description: str = "") -> Dict[str, Any]:
    """Create a site in an organization."""
    with get_db_session() as db:
        payload = SiteCreate(site_id=site_id, name=name, description=description)
        return _call(lambda: create_site(org_id, payload, db=db))


def sites_update(site_id: str, name: Optional[str] = None, description: Optional[str] = None) -> Dict[str, Any]:
    """Change a site's name or description."""
    with get_db_session() as db:
        payload = SiteUpdate(name=name, description=description)
        return _call(lambda: update_site(site_id, payload, db=db))


def sites_delete(site_id: str) -> Dict[str, Any]:
    """Delete a site."""
    with get_db_session() as db:
        return _call(lambda: delete_site(site_id, db=db))


def classifications_list() -> Dict[str, Any]:
    """List classifications."""
    with get_db_session() as db:
        return _call(lambda: list_classifications(db=db))


def classifications_create(classification_id: str, description: str, org_id: Optional[str] = None) -> Dict[str, Any]:
    """Create a classification."""
    with get_db_session() as db:
        payload = ClassificationCreate(classification_id=classification_id, description=description, org_id=org_id)
        return _call(lambda: create_classification(payload, db=db))


def classifications_update(classstructure_id: str, description: str) -> Dict[str, Any]:
    """Change a classification's description."""
    with get_db_session() as db:
        payload = ClassificationUpdate(description=description)
        return _call(lambda: update_classification(classstructure_id, payload, db=db))


def classifications_delete(classstructure_id: str) -> Dict[str, Any]:
    """Delete a classification that has no children."""
    with get_db_session() as db:
        return _call(lambda: delete_classification(classstructure_id, db=db))


def failure_nodes_list(org_id: str) -> Dict[str, Any]:
    """List the failure class, problem, cause, and remedy tree for an organization."""
    with get_db_session() as db:
        return _call(lambda: get_failure_nodes(org_id=org_id, db=db))


def failure_nodes_create(
    org_id: str,
    code: str,
    description: str,
    node_type: str,
    parent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Add a failure node. node_type is class, problem, cause, or remedy.
    A class has no parent. A problem sits under a class, a cause under a problem,
    and a remedy under a cause.
    """
    with get_db_session() as db:
        payload = FailureNodeIn(
            org_id=org_id,
            code=code,
            description=description,
            node_type=node_type,
            parent_id=parent_id,
        )
        return _call(lambda: post_failure_node(payload, db=db))


def failure_codes_update(org_id: str, code: str, description: str) -> Dict[str, Any]:
    """Change the description of a failure code."""
    with get_db_session() as db:
        payload = FailureDescriptionIn(description=description)
        return _call(lambda: put_failure_code(org_id, code, payload, db=db))


def failure_nodes_delete(node_id: str) -> Dict[str, Any]:
    """Delete a failure node and the nodes under it."""
    with get_db_session() as db:
        return _call(lambda: remove_failure_node(node_id, db=db))


def failure_codes_delete(org_id: str, code: str) -> Dict[str, Any]:
    """Delete a failure code after it has been removed from the failure tree."""
    with get_db_session() as db:
        return _call(lambda: remove_failure_code(org_id, code, db=db))
