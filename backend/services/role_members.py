"""The people in a People role, and the people who are in no role.

Every change to who is in a role goes through set_role_people, so the history is complete.
Nothing here commits: the caller does, so a change and its history are saved together.

Each change takes `who`, which gives the id of whoever makes it. It is only asked when someone
really joins or leaves, because inside CompassX the answer comes from CompassX.
"""
from typing import Any, Callable, Dict, Iterable, List, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Query, Session

from backend.models.base import utc_now
from backend.models.person import Person, PersonGroupMember
from backend.models.task_assignment import TaskAssignment
from backend.models.workflow_role import (
    GROUP_ROLE_TYPE,
    PEOPLE_ROLE_TYPE,
    WorkflowRole,
    WorkflowRoleMember,
    WorkflowRoleMemberLog,
)
from backend.services.human_workflow import OPEN_ASSIGNMENT_STATUSES


def clean_ids(values: Optional[Iterable[Any]]) -> List[str]:
    """Ids in capitals, without blanks or repeats, in the order given."""
    ids = (str(value or "").strip().upper() for value in values or [])
    return list(dict.fromkeys(item for item in ids if item))


def people_by_id(db: Session, person_ids: Iterable[str]) -> Dict[str, Person]:
    ids = list(person_ids)
    if not ids:
        return {}
    return {person.person_id: person for person in db.query(Person).filter(Person.person_id.in_(ids)).all()}


def lock_role(db: Session, role_id: str) -> Optional[WorkflowRole]:
    """Reads a role that is about to change. On PostgreSQL a second change to the same role waits for the first.

    With key_share, tasks that are being created from the role do not wait.
    """
    return (
        db.query(WorkflowRole)
        .filter(WorkflowRole.id == role_id)
        .populate_existing()
        .with_for_update(key_share=True)
        .first()
    )


def set_role_people(
    db: Session, role: WorkflowRole, person_ids: Iterable[str], who: Callable[[], str]
) -> Dict[str, List[str]]:
    """Makes these the people of a People role, and records who joined and who left."""
    wanted = list(dict.fromkeys(person_ids))
    current = role.people_ids()
    added = sorted(set(wanted) - set(current))
    removed = [person_id for person_id in current if person_id not in set(wanted)]
    if not added and not removed:
        return {"added": [], "removed": []}

    actor_id = who()
    now = utc_now()
    rows = {member.person_id: member for member in role.members}
    kept = [
        # A role saved before roles had members gets a row for its one person here.
        rows.get(person_id) or WorkflowRoleMember(person_id=person_id, added_at=role.created_at or now)
        for person_id in current
        if person_id not in removed
    ]
    role.members = kept + [WorkflowRoleMember(person_id=person_id, added_by=actor_id, added_at=now) for person_id in added]
    role.person_id = role.members[0].person_id if role.members else None

    people = people_by_id(db, added + removed)
    for action, ids in (("ADDED", added), ("REMOVED", removed)):
        for person_id in ids:
            person = people.get(person_id)
            db.add(WorkflowRoleMemberLog(
                role_id=role.id,
                role_name=role.name,
                person_id=person_id,
                person_name=person.display_name if person else person_id,
                action=action,
                changed_by=actor_id,
                changed_at=now,
            ))
    return {"added": added, "removed": removed}


def add_to_role(
    db: Session, role: WorkflowRole, person_ids: Iterable[str], who: Callable[[], str]
) -> Dict[str, List[str]]:
    return set_role_people(db, role, role.people_ids() + list(person_ids), who)


def remove_from_role(
    db: Session, role: WorkflowRole, person_ids: Iterable[str], who: Callable[[], str]
) -> Dict[str, List[str]]:
    leaving = set(person_ids)
    return set_role_people(db, role, [pid for pid in role.people_ids() if pid not in leaving], who)


def people_role_ids_of(db: Session, person_id: str) -> List[str]:
    """The People roles this person is in."""
    member_of = select(WorkflowRoleMember.role_id).where(WorkflowRoleMember.person_id == person_id)
    rows = (
        db.query(WorkflowRole.id)
        .filter(
            WorkflowRole.role_type == PEOPLE_ROLE_TYPE,
            or_(
                WorkflowRole.id.in_(member_of),
                (WorkflowRole.person_id == person_id) & ~WorkflowRole.members.any(),
            ),
        )
        .order_by(WorkflowRole.id)
        .all()
    )
    return [row.id for row in rows]


def group_roles_of(db: Session, person_id: str) -> List[WorkflowRole]:
    """The Person Group roles this person is in, because they are a member of the group."""
    groups = select(PersonGroupMember.group_name).where(PersonGroupMember.person_id == person_id)
    return (
        db.query(WorkflowRole)
        .filter(WorkflowRole.role_type == GROUP_ROLE_TYPE, WorkflowRole.group_name.in_(groups))
        .order_by(WorkflowRole.name)
        .all()
    )


def take_out_of_all_roles(db: Session, person_id: str, who: Callable[[], str]) -> None:
    """Used before a person is deleted. Saves at once, so the member rows go before the person does."""
    for role_id in people_role_ids_of(db, person_id):
        role = lock_role(db, role_id)
        if role:
            remove_from_role(db, role, [person_id], who)
    db.flush()


def people_without_role(db: Session) -> Query:
    """Active people who are in no People role, and in no group that a Person Group role points at."""
    in_people_role = (
        select(WorkflowRoleMember.person_id)
        .join(WorkflowRole, WorkflowRole.id == WorkflowRoleMember.role_id)
        .where(WorkflowRole.role_type == PEOPLE_ROLE_TYPE)
    )
    only_person_of_role = select(WorkflowRole.person_id).where(
        WorkflowRole.role_type == PEOPLE_ROLE_TYPE,
        WorkflowRole.person_id.is_not(None),
        ~WorkflowRole.members.any(),
    )
    in_group_role = (
        select(PersonGroupMember.person_id)
        .join(WorkflowRole, WorkflowRole.group_name == PersonGroupMember.group_name)
        .where(WorkflowRole.role_type == GROUP_ROLE_TYPE)
    )
    return db.query(Person).filter(
        Person.status == "ACTIVE",
        Person.person_id.not_in(in_people_role),
        Person.person_id.not_in(only_person_of_role),
        Person.person_id.not_in(in_group_role),
    )


def workspace_users_not_in_people(db: Session, members: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    """The CompassX users of this workspace who have no record in People yet."""
    users: Dict[str, str] = {}
    for member in members:
        email = str(member.get("email") or "").strip().lower()
        if member.get("principal_type") == "user" and email:
            users.setdefault(email, str(member.get("display_name") or email))
    if not users:
        return []
    known = set()
    rows = db.query(Person.person_id, Person.primary_email).filter(
        or_(
            func.lower(Person.primary_email).in_(list(users)),
            Person.person_id.in_([email.upper() for email in users]),
        )
    )
    for person_id, primary_email in rows:
        known.update({person_id.lower(), (primary_email or "").lower()})
    return sorted(
        ({"email": email, "display_name": name} for email, name in users.items() if email not in known),
        key=lambda user: user["display_name"].lower(),
    )


def open_task_counts(db: Session, role_id: str, person_ids: Iterable[str]) -> Dict[str, int]:
    """How many open tasks each of these people holds from this role."""
    ids = list(person_ids)
    if not ids:
        return {}
    rows = (
        db.query(TaskAssignment.assigned_person_id, func.count())
        .filter(
            TaskAssignment.role_id == role_id,
            TaskAssignment.status.in_(OPEN_ASSIGNMENT_STATUSES),
            TaskAssignment.assigned_person_id.in_(ids),
        )
        .group_by(TaskAssignment.assigned_person_id)
        .all()
    )
    return {person_id: count for person_id, count in rows}


def describe_role_people(db: Session, role: WorkflowRole) -> Dict[str, Any]:
    """Who is in the role, by name. Only a People role has a list of its own; a group role shows its group."""
    source = None
    ids: List[str] = []
    if role.is_people_role:
        source = "role"
        ids = role.people_ids()
    elif role.role_type == GROUP_ROLE_TYPE and role.group:
        source = "group"
        ids = [member.person_id for member in role.group.members]

    people = people_by_id(db, ids)
    tasks = open_task_counts(db, role.id, ids)
    items = []
    for person_id in ids:
        person = people.get(person_id)
        items.append({
            "person_id": person_id,
            "display_name": person.display_name if person else person_id,
            "primary_email": person.primary_email if person else None,
            "status": person.status if person else "MISSING",
            "open_tasks": tasks.get(person_id, 0),
        })
    items.sort(key=lambda item: (item["display_name"].lower(), item["person_id"]))
    return {
        "role_id": role.id,
        "source": source,
        "group_name": role.group_name if source == "group" else None,
        "items": items,
        "total": len(items),
    }


def role_history(db: Session, role_id: str, limit: int, offset: int) -> Dict[str, Any]:
    """Who joined and left the role, newest first. Still there after the role is deleted."""
    query = db.query(WorkflowRoleMemberLog).filter(WorkflowRoleMemberLog.role_id == role_id)
    rows = (
        query.order_by(
            WorkflowRoleMemberLog.changed_at.desc(),
            WorkflowRoleMemberLog.person_name,
            WorkflowRoleMemberLog.id,
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"role_id": role_id, "items": [row.to_dict() for row in rows], "total": query.count()}
