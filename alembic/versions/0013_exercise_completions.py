"""Add individual prescribed-exercise completion occurrences."""

import sqlalchemy as sa

from alembic import context, op

revision = "0013_exercise_completions"
down_revision = "0012_refresh_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("prescription_completions", sa.Column("exercise_id", sa.String(36), nullable=True))
    op.add_column("prescription_completions", sa.Column("occurrence_date", sa.Date(), nullable=True))
    op.add_column("prescription_completions", sa.Column("responsible_user_id", sa.String(36), nullable=True))

    op.create_foreign_key(
        "fk_completion_exercise",
        "prescription_completions",
        "prescribed_exercises",
        ["exercise_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_completion_responsible_user",
        "prescription_completions",
        "users",
        ["responsible_user_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_exercise_occurrence_completion",
        "prescription_completions",
        ["exercise_id", "occurrence_date"],
    )
    if context.is_offline_mode():
        return

    prescriptions = sa.table(
        "prescriptions",
        sa.column("id", sa.String()),
        sa.column("patient_id", sa.String()),
    )
    patients = sa.table(
        "patients",
        sa.column("id", sa.String()),
        sa.column("user_id", sa.String()),
    )
    completions = sa.table(
        "prescription_completions",
        sa.column("id", sa.String()),
        sa.column("prescription_id", sa.String()),
        sa.column("completed_at", sa.DateTime(timezone=True)),
        sa.column("occurrence_date", sa.Date()),
        sa.column("responsible_user_id", sa.String()),
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(completions.c.id, completions.c.prescription_id, completions.c.completed_at)
    ).mappings()
    backfills = list(rows)
    for row in backfills:
        patient_id = connection.execute(
            sa.select(prescriptions.c.patient_id).where(prescriptions.c.id == row["prescription_id"])
        ).scalar_one_or_none()
        if patient_id is None:
            continue
        responsible_user_id = connection.execute(
            sa.select(patients.c.user_id).where(patients.c.id == patient_id)
        ).scalar_one_or_none()
        occurrence_date = row["completed_at"].date()
        connection.execute(
            completions.update()
            .where(completions.c.id == row["id"])
            .values(
                occurrence_date=occurrence_date,
                responsible_user_id=responsible_user_id,
            )
        )


def downgrade() -> None:
    op.drop_constraint("fk_completion_responsible_user", "prescription_completions", type_="foreignkey")
    op.drop_constraint("fk_completion_exercise", "prescription_completions", type_="foreignkey")
    op.drop_constraint("uq_exercise_occurrence_completion", "prescription_completions", type_="unique")
    op.drop_column("prescription_completions", "responsible_user_id")
    op.drop_column("prescription_completions", "occurrence_date")
    op.drop_column("prescription_completions", "exercise_id")
