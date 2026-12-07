"""initial schema"""

from __future__ import annotations

from sqlalchemy import text
from alembic import op

revision = "20261207_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_log_entries_task_level", "log_entries", ["task_id", "level"])
    op.create_index("ix_log_entries_task_host", "log_entries", ["task_id", "host_id"])
    op.create_index("ix_abnormal_patterns_task_count", "abnormal_patterns", ["task_id", "count"])
    op.create_index("ix_schedules_enabled", "schedules", ["enabled"])
    op.create_index("ix_alert_records_report", "alert_records", ["report_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        op.execute(
            text(
                "CREATE INDEX ix_log_entries_message_trgm "
                "ON log_entries USING gin (message gin_trgm_ops)"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(text("DROP INDEX IF EXISTS ix_log_entries_message_trgm"))
    op.drop_index("ix_alert_records_report", table_name="alert_records")
    op.drop_index("ix_schedules_enabled", table_name="schedules")
    op.drop_index("ix_abnormal_patterns_task_count", table_name="abnormal_patterns")
    op.drop_index("ix_log_entries_task_host", table_name="log_entries")
    op.drop_index("ix_log_entries_task_level", table_name="log_entries")
