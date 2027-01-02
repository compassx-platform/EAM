from datetime import timezone
from typing import List, Optional

from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base
from backend.models.base import generate_uuid, utc_now

PEOPLE_ROLE_TYPE = "PERSON"
GROUP_ROLE_TYPE = "PERSON_GROUP"


class WorkflowRole(Base):
    """Dynamic recipient resolver (Enterprise EAM MAXROLE analogue).

    Used primarily by Workflow Task Nodes, Escalations, and Communication
    Actions to dynamically determine assignees/recipients at runtime.

    Role Types:
      - PERSON: The people in this role, one or many (members). Shown as "People".
      - PERSON_GROUP: Sequenced team or broadcast work group (group_name).
      - DATASET_ATTRIBUTE: Dynamic attribute on the record (e.g. reported_by, supervisor_id).
      - EMAIL_ADDRESS: Static or dynamic email target.
    """
    __tablename__ = "workflow_role"

    id = Column(String(50), primary_key=True)  # ROLE_ID in uppercase, e.g. ROLE_SUPERVISOR
    name = Column(String(100), nullable=False)
    description = Column(String(255), nullable=True)
    role_type = Column(String(30), nullable=False)  # 'PERSON' | 'PERSON_GROUP' | 'DATASET_ATTRIBUTE' | 'EMAIL_ADDRESS'

    # Target parameters based on role_type
    # For PERSON, person_id is the first of the members, for callers that read only this column.
    # A role saved before roles had members has person_id and no member rows.
    person_id = Column(String(50), ForeignKey("person.person_id", ondelete="SET NULL"), nullable=True)
    group_name = Column(String(50), ForeignKey("person_group.group_name", ondelete="SET NULL"), nullable=True)
    field_name = Column(String(100), nullable=True)  # custom_fields key or record field
    email_address = Column(String(255), nullable=True)

    # Resolution strategy for PERSON_GROUP: 'broadcast' | 'sequence_first_available' | 'default_member'
    resolution_strategy = Column(String(50), nullable=False, default="broadcast")

    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    person = relationship("Person", foreign_keys=[person_id])
    group = relationship("PersonGroup", foreign_keys=[group_name])
    members = relationship(
        "WorkflowRoleMember",
        cascade="all, delete-orphan",
        order_by="[WorkflowRoleMember.added_at, WorkflowRoleMember.person_id]",
    )

    @property
    def is_people_role(self) -> bool:
        return (self.role_type or "").upper() == PEOPLE_ROLE_TYPE

    def people_ids(self) -> List[str]:
        """The ids of everyone in a People role, first added first. Empty for the other role types."""
        if not self.is_people_role:
            return []
        if self.members:
            return [member.person_id for member in self.members]
        return [self.person_id] if self.person_id else []

    def to_dict(self, member_count: Optional[int] = None):
        """A list of roles passes member_count, so it does not load everyone in each role to count them."""
        if member_count is None:
            people_count = len(self.people_ids())
        else:
            people_count = member_count or (1 if self.person_id else 0)
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "role_type": self.role_type,
            "person_id": self.person_id,
            "person_name": self.person.display_name if self.person else None,
            "people_count": people_count if self.is_people_role else None,
            "group_name": self.group_name,
            "group_description": self.group.description if self.group else None,
            "field_name": self.field_name,
            "email_address": self.email_address,
            "resolution_strategy": self.resolution_strategy,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WorkflowRoleMember(Base):
    """One person in a People role. Change it only through services/role_members.py, which keeps the history."""
    __tablename__ = "workflow_role_member"

    role_id = Column(String(50), ForeignKey("workflow_role.id", ondelete="CASCADE"), primary_key=True)
    person_id = Column(String(50), ForeignKey("person.person_id", ondelete="CASCADE"), primary_key=True, index=True)
    added_by = Column(String(255), nullable=True)  # Empty for the person a role had before it could hold many
    added_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkflowRoleMemberLog(Base):
    """Who joined or left a role, when, and who did it. Rows are only ever added.

    It keeps the names and has no foreign keys, so the history stays after a role or a person is deleted.
    """
    __tablename__ = "workflow_role_member_log"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    role_id = Column(String(50), nullable=False, index=True)
    role_name = Column(String(100), nullable=False)
    person_id = Column(String(50), nullable=False, index=True)
    person_name = Column(String(255), nullable=False)
    action = Column(String(20), nullable=False)  # 'ADDED' | 'REMOVED'
    changed_by = Column(String(255), nullable=False)
    changed_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    def to_dict(self):
        changed_at = self.changed_at
        if changed_at and changed_at.tzinfo is None:  # SQLite gives UTC times back without their zone
            changed_at = changed_at.replace(tzinfo=timezone.utc)
        return {
            "id": self.id,
            "role_id": self.role_id,
            "role_name": self.role_name,
            "person_id": self.person_id,
            "person_name": self.person_name,
            "action": self.action,
            "changed_by": self.changed_by,
            "changed_at": changed_at.isoformat() if changed_at else None,
        }
