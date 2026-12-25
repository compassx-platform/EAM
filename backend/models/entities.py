from sqlalchemy import Column, Index, Integer, String
from backend.database import Base
from backend.models.base import EntityBaseMixin, EntityEventBaseMixin

class DynamicEntity(EntityBaseMixin, Base):
    """
    Universal entity storage for all user-defined entity types.
    Polymorphically stores any user-defined schema via entity_type and custom_fields.
    """
    __tablename__ = "dynamic_entity"
    # Two records of one type can never share a number. Records without a number are not compared.
    __table_args__ = (
        Index("uq_dynamic_entity_record_number", "entity_type", "record_number", unique=True),
    )

    record_number = Column(String(40), nullable=True)  # The short ID people use, e.g. 'WO-1001'
    record_seq = Column(Integer, nullable=True, index=True)  # Its number alone, e.g. 1001

    def to_dict(self):
        return {**super().to_dict(), "record_number": self.record_number}

class DynamicEntityEvent(EntityEventBaseMixin, Base):
    """
    Universal immutable event log for all user-defined entity types.
    """
    __tablename__ = "dynamic_entity_event"

# Generic aliases
EntityInstance = DynamicEntity
EntityEvent = DynamicEntityEvent

def get_entity_models(entity_type: str = ""):
    """
    Returns the polymorphic entity and event models used for all user-defined entities.
    """
    return DynamicEntity, DynamicEntityEvent
