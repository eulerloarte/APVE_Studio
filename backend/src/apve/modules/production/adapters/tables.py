from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from apve.modules.projects.public import projects

metadata = MetaData()
projects.to_metadata(metadata)

productions = Table(
    "productions",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("project_id", String(36), ForeignKey("core.projects.id"), nullable=False, index=True),
    Column("state", String(32), nullable=False),
    Column("version", Integer, nullable=False),
    Column("execution_version", Integer, nullable=False),
    Column("plan_version", Integer, nullable=False),
    Column("workflow_type", String(16), nullable=False),
    Column("workflow_version", String(16), nullable=False),
    Column("brief", JSONB, nullable=False),
    Column("snapshot_id", String(128)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "version >= 1 AND execution_version >= 1 AND plan_version >= 0",
        name="production_versions_positive",
    ),
    CheckConstraint("workflow_type = 'GENERATOR'", name="production_generator_only"),
    schema="production",
)
plans = Table(
    "plan_versions",
    metadata,
    Column("production_id", String(36), ForeignKey("production.productions.id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("plan", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("version >= 1", name="plan_version_positive"),
    schema="production",
)
events = Table(
    "state_events",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("production_id", String(36), ForeignKey("production.productions.id"), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("data", JSONB, nullable=False),
    UniqueConstraint("production_id", "sequence", name="one_production_event_per_sequence"),
    schema="production",
)
creative_narratives = Table(
    "creative_narratives",
    metadata,
    Column(
        "production_id",
        String(36),
        ForeignKey("production.productions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("plan_version", Integer, primary_key=True),
    Column("context_hash", String(64), primary_key=True),
    Column("plan", JSONB, nullable=False),
    schema="production",
)
jobs = Table(
    "jobs",
    metadata,
    Column("id", String(36), primary_key=True),
    Column(
        "production_id",
        String(36),
        ForeignKey("production.productions.id"),
        nullable=False,
        index=True,
    ),
    Column("execution_version", Integer, nullable=False),
    Column("plan_version", Integer, nullable=False),
    Column("production_version", Integer, nullable=False),
    Column("snapshot_id", String(128)),
    Column("kind", String(32), nullable=False),
    Column("stage", String(32), nullable=False),
    Column("status", String(16), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("fencing_token", Integer, nullable=False),
    Column("worker_id", String(128)),
    Column("lease_until", DateTime(timezone=True)),
    Column("deadline", DateTime(timezone=True)),
    Column("available_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("correlation_id", String(128), nullable=False),
    CheckConstraint("attempt >= 1 AND fencing_token >= 0", name="job_version_nonnegative"),
    CheckConstraint(
        "status IN ('PENDING','LEASED','SUCCEEDED','FAILED','CANCELLED')", name="known_job_status"
    ),
    UniqueConstraint("production_id", "production_version", name="one_job_per_state_transition"),
    Index("ix_job_status_lease", "status", "lease_until"),
    schema="production",
)
outbox = Table(
    "outbox_events",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("job_id", String(36), ForeignKey("production.jobs.id"), nullable=False, index=True),
    Column("routing_key", String(64), nullable=False),
    Column("body", JSONB, nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True)),
    Column("last_error", Text),
    Index("ix_outbox_available", "published_at", "available_at"),
    schema="production",
)
creative_work_units = Table(
    "creative_work_units",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column(
        "production_id",
        String(36),
        ForeignKey("production.productions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "job_id", String(36), ForeignKey("production.jobs.id", ondelete="SET NULL"), unique=True
    ),
    Column("document", JSONB, nullable=False),
    Column("value", JSONB),
    Column("started_at", DateTime(timezone=True)),
    CheckConstraint("revision >= 1", name="creative_work_unit_revision_positive"),
    schema="production",
)
creative_brains = Table(
    "creative_brains",
    metadata,
    Column(
        "production_id",
        String(36),
        ForeignKey("production.productions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("plan_version", Integer, primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("checkpoint", String(36), nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("markdown", Text, nullable=False),
    Column("execution", JSONB),
    schema="production",
)
inbox = Table(
    "inbox_messages",
    metadata,
    Column("message_id", String(128), primary_key=True),
    Column("idempotency_key", String(128), nullable=False, unique=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
    schema="production",
)
artifacts = Table(
    "artifacts",
    metadata,
    Column("id", String(128), primary_key=True),
    Column(
        "project_id",
        String(36),
        ForeignKey("core.projects.id", name="fk_upload_project"),
        index=True,
    ),
    Column("production_id", String(36), ForeignKey("production.productions.id"), index=True),
    Column("job_id", String(36), ForeignKey("production.jobs.id")),
    Column("execution_version", Integer),
    Column("kind", String(64), nullable=False),
    Column("uri", String(2048), nullable=False, unique=True),
    Column("sha256", String(64), nullable=False),
    Column("byte_size", BigInteger, nullable=False),
    Column("media_type", String(120), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("byte_size >= 0", name="artifact_byte_size_nonnegative"),
    schema="media",
)
