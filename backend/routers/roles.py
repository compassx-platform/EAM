import re
from typing import Callable, List, Optional, Dict, Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.models.workflow_role import PEOPLE_ROLE_TYPE, WorkflowRole, WorkflowRoleMember
from backend.models.person import Person, PersonGroup
from backend.routers.entities import signed_in_actor
from backend.services.compassx_users import CompassxUserError, fetch_workspace_members, user_token_from_header
from backend.services.role_members import (
    add_to_role,
    clean_ids,
    describe_role_people,
    lock_role,
    people_by_id,
    people_without_role,
    remove_from_role,
    role_history,
    set_role_people,
    workspace_users_not_in_people,
)
from backend.services.role_resolver import resolve_workflow_role, resolve_role_definition

ROLE_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._\-]{0,49}$")
ALLOWED_ROLE_TYPES = {"PERSON", "PERSON_GROUP", "DATASET_ATTRIBUTE", "EMAIL_ADDRESS"}
ALLOWED_STRATEGIES = {"broadcast", "sequence_first_available", "default_member"}

router = APIRouter(prefix="/roles", tags=["Roles & Task Routing"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RoleCreate(BaseModel):
    id: Optional[str] = None
    name: str
    description: Optional[str] = None
    role_type: str  # 'PERSON' | 'PERSON_GROUP' | 'DATASET_ATTRIBUTE' | 'EMAIL_ADDRESS'
    person_ids: Optional[List[str]] = None  # Everyone in a PERSON role
    person_id: Optional[str] = None  # The same, for one person
    group_name: Optional[str] = None
    field_name: Optional[str] = None
    email_address: Optional[str] = None
    resolution_strategy: Optional[str] = "broadcast"


class RoleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    role_type: Optional[str] = None
    person_ids: Optional[List[str]] = None  # Replaces everyone in the role
    person_id: Optional[str] = None
    group_name: Optional[str] = None
    field_name: Optional[str] = None
    email_address: Optional[str] = None
    resolution_strategy: Optional[str] = None


class RoleResolveRequest(BaseModel):
    custom_fields: Optional[Dict[str, Any]] = None
    entity_data: Optional[Dict[str, Any]] = None


class RolePeopleAdd(BaseModel):
    person_ids: List[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_role_id(raw_id: Optional[str], name: str) -> str:
    if raw_id and raw_id.strip():
        candidate = raw_id.strip().upper()
    else:
        slug = re.sub(r"[^A-Z0-9]+", "_", name.strip().upper()).strip("_")
        candidate = f"ROLE_{slug}" if not slug.startswith("ROLE_") else slug
    if not candidate:
        candidate = "ROLE_UNNAMED"
    candidate = candidate[:50]
    if not ROLE_ID_RE.match(candidate):
        raise HTTPException(
            status_code=400,
            detail=f"Role ID '{candidate}' is invalid — use uppercase letters, numbers, '.', '_', '-', max 50 chars",
        )
    return candidate


def _get_role(db: Session, role_id: str) -> WorkflowRole:
    role = db.query(WorkflowRole).filter(WorkflowRole.id == role_id.upper()).first()
    if not role:
        raise HTTPException(status_code=404, detail=f"Role '{role_id}' not found")
    return role


def _role_to_change(db: Session, role_id: str) -> WorkflowRole:
    role = lock_role(db, role_id.upper())
    if not role:
        raise HTTPException(status_code=404, detail=f"Role '{role_id}' not found")
    return role


def _people_role_to_change(db: Session, role_id: str) -> WorkflowRole:
    role = _role_to_change(db, role_id)
    if not role.is_people_role:
        raise HTTPException(
            status_code=400,
            detail=f"'{role.name}' has no list of people of its own. Change its type to People first.",
        )
    return role


def _people_in_payload(payload) -> Optional[List[str]]:
    """The people a request names, or None when it says nothing about them."""
    if payload.person_ids is not None:
        return clean_ids(payload.person_ids)
    if payload.person_id is not None:
        return clean_ids([payload.person_id])
    return None


def commit_people(db: Session) -> None:
    """Saves a change to who is in a role. Two people changing the same role at once get a clear answer."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Someone else changed this role at the same moment. Refresh and try again.",
        )


def check_people_can_join(db: Session, person_ids: List[str]) -> None:
    for person in people_by_id(db, person_ids).values():
        if person.status != "ACTIVE":
            raise HTTPException(status_code=400, detail=f"{person.display_name} is inactive and cannot be added to a role")


def _validate_role_params(db: Session, role_type: str, person_ids: Optional[List[str]], group_name: Optional[str]):
    t = role_type.upper()
    if t not in ALLOWED_ROLE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role_type '{role_type}'. Allowed types: {sorted(ALLOWED_ROLE_TYPES)}",
        )
    if t == "PERSON" and person_ids:
        known = people_by_id(db, person_ids)
        for person_id in person_ids:
            if person_id not in known:
                raise HTTPException(status_code=400, detail=f"Person '{person_id}' does not exist in People module")
    elif t == "PERSON_GROUP" and group_name:
        g = db.query(PersonGroup).filter(PersonGroup.group_name == group_name.upper()).first()
        if not g:
            raise HTTPException(status_code=400, detail=f"Person group '{group_name}' does not exist")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("")
def list_roles(
    search: Optional[str] = Query(None, description="Search by ID, name, description, person, or group"),
    role_type: Optional[str] = Query(None, description="Filter by role_type"),
    db: Session = Depends(get_db),
):
    query = db.query(WorkflowRole)
    if role_type:
        query = query.filter(WorkflowRole.role_type == role_type.upper())
    if search and search.strip():
        term = f"%{search.strip()}%"
        people = select(Person.person_id).where(Person.person_id.ilike(term) | Person.display_name.ilike(term))
        query = query.filter(
            (WorkflowRole.id.ilike(term))
            | (WorkflowRole.name.ilike(term))
            | (WorkflowRole.description.ilike(term))
            | ((WorkflowRole.role_type == PEOPLE_ROLE_TYPE) & WorkflowRole.person_id.in_(people))
            | (WorkflowRole.members.any(WorkflowRoleMember.person_id.in_(people)))
            | (WorkflowRole.group_name.ilike(term))
        )
    roles = query.order_by(WorkflowRole.id.asc()).all()
    counts = dict(db.query(WorkflowRoleMember.role_id, func.count()).group_by(WorkflowRoleMember.role_id).all())
    return {"items": [r.to_dict(member_count=counts.get(r.id, 0)) for r in roles], "total": len(roles)}


@router.post("", status_code=201)
def create_role(
    payload: RoleCreate,
    who: Callable[[], str] = Depends(signed_in_actor),
    db: Session = Depends(get_db),
):
    role_id = _normalize_role_id(payload.id, payload.name)
    existing = db.query(WorkflowRole).filter(WorkflowRole.id == role_id).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Role with ID '{role_id}' already exists")

    role_type = payload.role_type.upper()
    person_ids = _people_in_payload(payload) or []
    group_name = payload.group_name.upper() if payload.group_name else None
    strategy = payload.resolution_strategy or "broadcast"
    if strategy not in ALLOWED_STRATEGIES:
        strategy = "broadcast"

    _validate_role_params(db, role_type, person_ids, group_name)
    if payload.person_ids:
        check_people_can_join(db, person_ids)

    role = WorkflowRole(
        id=role_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        role_type=role_type,
        group_name=group_name,
        field_name=payload.field_name.strip() if payload.field_name else None,
        email_address=payload.email_address.strip() if payload.email_address else None,
        resolution_strategy=strategy,
    )
    db.add(role)
    db.flush()
    if role.is_people_role:
        set_role_people(db, role, person_ids, who)
    commit_people(db)
    db.refresh(role)
    return role.to_dict()


@router.get("/no-role")
def list_people_without_role(
    search: Optional[str] = Query(None, description="Search by ID, name, or email"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    x_user_token: Optional[str] = Header(None, alias="X-Compassx-User-Token"),
    x_workspace_id: Optional[str] = Header(None, alias="X-Workspace-Id"),
    x_workspace_slug: Optional[str] = Header(None, alias="X-Workspace-Slug"),
    db: Session = Depends(get_db),
):
    """
    Active people who are in no role. It is worked out each time, so nobody has to keep it up to date.
    Inside CompassX it also names the workspace users who are not in People yet.
    """
    members: List[Dict[str, Any]] = []
    workspace_error = None
    token = user_token_from_header(x_user_token)
    if token and x_workspace_id:
        try:
            members = fetch_workspace_members(token, x_workspace_id, x_workspace_slug)
        except CompassxUserError as exc:
            workspace_error = {"status": exc.status_code, "message": exc.detail}

    term = (search or "").strip()
    query = people_without_role(db)
    if term:
        like = f"%{term}%"
        query = query.filter(
            Person.person_id.ilike(like) | Person.display_name.ilike(like) | Person.primary_email.ilike(like)
        )
    total = query.count()
    people = query.order_by(Person.display_name, Person.person_id).offset(offset).limit(limit).all()
    return {
        "items": [
            {
                "person_id": person.person_id,
                "display_name": person.display_name,
                "primary_email": person.primary_email,
                "status": person.status,
            }
            for person in people
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "workspace_users": [
            user for user in workspace_users_not_in_people(db, members)
            if term.lower() in user["email"] or term.lower() in user["display_name"].lower()
        ],
        "workspace_error": workspace_error,
    }


@router.get("/{role_id}")
def get_role(role_id: str, db: Session = Depends(get_db)):
    return _get_role(db, role_id).to_dict()


@router.put("/{role_id}")
def update_role(
    role_id: str,
    payload: RoleUpdate,
    who: Callable[[], str] = Depends(signed_in_actor),
    db: Session = Depends(get_db),
):
    role = _role_to_change(db, role_id)
    role_type = payload.role_type.upper() if payload.role_type is not None else role.role_type
    person_ids = _people_in_payload(payload) if role_type == PEOPLE_ROLE_TYPE else None
    in_role = role.people_ids()
    _validate_role_params(
        db, role_type, person_ids, payload.group_name if payload.group_name is not None else role.group_name
    )
    if person_ids is not None and payload.person_ids is not None:
        check_people_can_join(db, [person_id for person_id in person_ids if person_id not in in_role])
    elif person_ids is not None and len(in_role) > 1:
        # person_id names one person. Sending back the one that was read must not empty the rest of the role.
        if person_ids != clean_ids([role.person_id]):
            raise HTTPException(
                status_code=409,
                detail=f"'{role.name}' has {len(in_role)} people. Use person_ids, or add and remove people one by one.",
            )
        person_ids = None

    if payload.name is not None:
        role.name = payload.name.strip()
    if payload.description is not None:
        role.description = payload.description.strip() if payload.description else None
    if role_type != role.role_type:
        # Only a People role has people, so everyone leaves when the type changes.
        set_role_people(db, role, [], who)
        role.person_id = None
        role.role_type = role_type
    if person_ids is not None:
        set_role_people(db, role, person_ids, who)
    if payload.group_name is not None:
        role.group_name = payload.group_name.upper() if payload.group_name else None
    if payload.field_name is not None:
        role.field_name = payload.field_name.strip() if payload.field_name else None
    if payload.email_address is not None:
        role.email_address = payload.email_address.strip() if payload.email_address else None
    if payload.resolution_strategy is not None:
        if payload.resolution_strategy in ALLOWED_STRATEGIES:
            role.resolution_strategy = payload.resolution_strategy

    commit_people(db)
    db.refresh(role)
    return role.to_dict()


@router.delete("/{role_id}")
def delete_role(
    role_id: str,
    who: Callable[[], str] = Depends(signed_in_actor),
    db: Session = Depends(get_db),
):
    role = _role_to_change(db, role_id)
    if role.is_people_role:
        set_role_people(db, role, [], who)
        db.flush()
    db.delete(role)
    db.commit()
    return {"deleted": True, "id": role_id.upper()}


# People in a role

@router.get("/{role_id}/people")
def list_role_people(role_id: str, db: Session = Depends(get_db)):
    """Who is in the role, with how many open tasks each person holds from it."""
    return describe_role_people(db, _get_role(db, role_id))


@router.post("/{role_id}/people", status_code=201)
def add_role_people(
    role_id: str,
    payload: RolePeopleAdd,
    who: Callable[[], str] = Depends(signed_in_actor),
    db: Session = Depends(get_db),
):
    """Puts people in the role. Anyone who is in it already stays as they are."""
    who()  # Asked first, so the role is not held while CompassX answers
    role = _people_role_to_change(db, role_id)
    person_ids = clean_ids(payload.person_ids)
    if not person_ids:
        raise HTTPException(status_code=400, detail="Choose at least one person to add")
    _validate_role_params(db, role.role_type, person_ids, None)
    in_role = role.people_ids()
    check_people_can_join(db, [person_id for person_id in person_ids if person_id not in in_role])
    change = add_to_role(db, role, person_ids, who)
    commit_people(db)
    return {**describe_role_people(db, _get_role(db, role_id)), "added": change["added"]}


@router.delete("/{role_id}/people/{person_id}")
def remove_role_person(
    role_id: str,
    person_id: str,
    who: Callable[[], str] = Depends(signed_in_actor),
    db: Session = Depends(get_db),
):
    """Takes one person out of the role. The person, and the open tasks they hold, stay."""
    who()
    role = _people_role_to_change(db, role_id)
    change = remove_from_role(db, role, clean_ids([person_id]), who)
    if not change["removed"]:
        raise HTTPException(status_code=404, detail=f"Person '{person_id.upper()}' is not in '{role.name}'")
    commit_people(db)
    return {**describe_role_people(db, _get_role(db, role_id)), "removed": change["removed"]}


@router.get("/{role_id}/history")
def list_role_history(
    role_id: str,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Who joined and left the role, newest first. It also answers for a role that was deleted."""
    return role_history(db, role_id.upper(), limit, offset)


@router.post("/{role_id}/resolve")
def resolve_role_endpoint(
    role_id: str,
    payload: Optional[RoleResolveRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Tests dynamic resolution of a WorkflowRole with live check of Person availability and active delegates.
    """
    fields = payload.custom_fields if payload else {}
    entity = payload.entity_data if payload else {}
    result = resolve_workflow_role(
        db=db,
        role_id=role_id.upper(),
        custom_fields=fields,
        entity_data=entity,
    )
    return result


@router.post("/resolve-preview")
def preview_role_resolution(
    payload: RoleCreate,
    req_data: Optional[RoleResolveRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Tests dynamic resolution of an in-memory role configuration before saving.
    """
    role = WorkflowRole(
        id=payload.id or "PREVIEW_ROLE",
        name=payload.name,
        description=payload.description,
        role_type=payload.role_type.upper(),
        members=[WorkflowRoleMember(person_id=person_id) for person_id in _people_in_payload(payload) or []],
        group_name=payload.group_name.upper() if payload.group_name else None,
        field_name=payload.field_name,
        email_address=payload.email_address,
        resolution_strategy=payload.resolution_strategy or "broadcast",
    )
    fields = req_data.custom_fields if req_data else {}
    entity = req_data.entity_data if req_data else {}
    result = resolve_role_definition(
        db=db,
        role=role,
        custom_fields=fields,
        entity_data=entity,
    )
    return result
