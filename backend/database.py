import logging

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from backend.config import settings

logger = logging.getLogger("compassx.database")

# Database Engine Configuration (PostgreSQL / SQLite)
db_url = settings.sync_database_url
if not settings.is_production and not settings.DATABASE_URL:
    db_url = "sqlite:////tmp/eam.db"

if db_url.startswith("sqlite"):
    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
        echo=False,
        future=True,
    )
else:
    engine = create_engine(
        db_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        pool_recycle=1800,
        echo=False,
        future=True,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def _ensure_column(db: Session, table: str, column: str, ddl: str) -> None:
    """Idempotently adds a nullable column to an existing table in PostgreSQL/SQLite if missing (never drops or modifies data)."""
    try:
        bind = db.get_bind()
        if bind.dialect.name == "sqlite":
            with bind.connect() as conn:
                res = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                col_names = [r[1] for r in res]
                if column not in col_names:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
                    conn.commit()
        else:
            res = db.execute(text(
                "SELECT column_name FROM information_schema.columns "
                f"WHERE table_name = '{table}' AND column_name = '{column}'"
            )).fetchall()
            if not res:
                db.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
                db.commit()
    except Exception:
        db.rollback()

def _ensure_index(db: Session, name: str, ddl: str) -> None:
    """Idempotently adds an index to an existing table in PostgreSQL/SQLite if missing."""
    try:
        db.execute(text(ddl))
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(f"[CompassX] Index '{name}' could not be added: {exc}")

def ensure_schema_compatibility(db: Session) -> None:
    """Idempotently ensures backward compatibility schema columns exist without altering or dropping any data."""
    _ensure_column(db, "entity_field", "label", "label VARCHAR(100)")
    _ensure_column(db, "entity_field", "autonumber_sequence", "autonumber_sequence VARCHAR(50)")
    _ensure_column(db, "entity_field", "reference_multiple", "reference_multiple BOOLEAN DEFAULT false")
    _ensure_column(db, "entity_field", "autonumber_level", "autonumber_level VARCHAR(20)")
    _ensure_column(db, "app_user", "person_id", "person_id VARCHAR(50)")
    _ensure_column(db, "entity_form", "version_number", "version_number INTEGER DEFAULT 1")
    _ensure_column(db, "entity_form", "version_label", "version_label VARCHAR(50) DEFAULT 'v1'")
    _ensure_column(db, "entity_form", "tabs", "tabs JSON")
    _ensure_column(db, "entity_form_version", "tabs", "tabs JSON")
    _ensure_column(db, "entity_type_definition", "version_number", "version_number INTEGER DEFAULT 1")
    _ensure_column(db, "entity_type_definition", "version_label", "version_label VARCHAR(50) DEFAULT 'v1'")
    _ensure_column(db, "entity_type_definition", "statuses", "statuses JSON")
    _ensure_column(db, "entity_type_definition", "children", "children JSON")
    _ensure_column(db, "entity_type_definition", "list_columns", "list_columns JSON")
    _ensure_column(db, "entity_type_definition", "validation_conditions", "validation_conditions JSON")
    _ensure_column(db, "report_layout", "paper_size", "paper_size VARCHAR(10) DEFAULT 'a4'")
    _ensure_column(db, "report_layout", "orientation", "orientation VARCHAR(10) DEFAULT 'portrait'")
    _ensure_column(db, "entity_type_version", "statuses", "statuses JSON")
    _ensure_column(db, "dynamic_entity", "workflow_stage", "workflow_stage VARCHAR(100)")
    _ensure_column(db, "dynamic_entity", "record_number", "record_number VARCHAR(40)")
    _ensure_column(db, "dynamic_entity", "record_seq", "record_seq INTEGER")
    _ensure_index(
        db,
        "uq_dynamic_entity_record_number",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_dynamic_entity_record_number ON dynamic_entity (entity_type, record_number)",
    )
    _ensure_index(
        db,
        "ix_dynamic_entity_record_seq",
        "CREATE INDEX IF NOT EXISTS ix_dynamic_entity_record_seq ON dynamic_entity (record_seq)",
    )
    _ensure_column(db, "task_assignment", "escalated_to_person_id", "escalated_to_person_id VARCHAR(50)")
    _ensure_column(db, "task_assignment", "escalation_count", "escalation_count INTEGER DEFAULT 0")
    _ensure_column(db, "task_assignment", "escalated_at", "escalated_at TIMESTAMP")
    _ensure_column(db, "task_assignment", "escalation_reason", "escalation_reason VARCHAR(255)")
    _ensure_column(db, "task_assignment", "decision_event", "decision_event VARCHAR(100)")
    _ensure_column(db, "task_assignment", "decision_memo", "decision_memo VARCHAR(1000)")
    _ensure_column(db, "task_assignment", "decided_at", "decided_at TIMESTAMP")
    _ensure_column(db, "location", "classstructure_id", "classstructure_id VARCHAR(50)")
    _ensure_column(db, "location", "classification_path", "classification_path VARCHAR(500)")
    _ensure_column(db, "asset", "classstructure_id", "classstructure_id VARCHAR(50)")
    _ensure_column(db, "asset", "classification_path", "classification_path VARCHAR(500)")
    _ensure_column(db, "class_spec", "section", "section VARCHAR(100)")
    _ensure_column(db, "class_spec", "apply_down_hierarchy", "apply_down_hierarchy BOOLEAN DEFAULT 1")
    _ensure_column(db, "asset_spec", "section", "section VARCHAR(100)")
    _ensure_column(db, "location_spec", "section", "section VARCHAR(100)")
    _ensure_column(db, "doc_folder", "parent_id", "parent_id VARCHAR(36)")
    _ensure_column(db, "location", "default_safety_plan_id", "default_safety_plan_id VARCHAR(50)")
    _ensure_column(db, "asset", "default_safety_plan_id", "default_safety_plan_id VARCHAR(50)")
    _ensure_column(db, "asset", "failure_class_code", "failure_class_code VARCHAR(50)")
    _ensure_column(db, "location", "failure_class_code", "failure_class_code VARCHAR(50)")
    _ensure_column(db, "person", "default_org_id", "default_org_id VARCHAR(50)")
