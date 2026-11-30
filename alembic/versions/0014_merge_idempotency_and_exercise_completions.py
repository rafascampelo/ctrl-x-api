"""Merge idempotency and exercise-completion migration branches."""

revision = "0014_merge_idempotency_and_exercise_completions"
down_revision = ("0012_idempotency", "0013_exercise_completions")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
