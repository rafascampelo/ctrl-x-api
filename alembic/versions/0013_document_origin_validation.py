"""Separate document upload origin, receipt, and clinical validation."""

import sqlalchemy as sa

from alembic import op

revision = "0013_document_origin_validation"
down_revision = "0012_refresh_sessions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("private_documents", sa.Column("uploaded_by_role", sa.String(12)))
    op.execute(sa.text(
        "UPDATE private_documents SET uploaded_by_role = "
        "(SELECT users.role FROM users WHERE users.id = private_documents.uploaded_by)"
    ))
    op.add_column("private_documents", sa.Column("document_kind", sa.String(10),
                                                 nullable=False, server_default="other"))
    op.add_column("private_documents", sa.Column("receipt_confirmed_at", sa.DateTime(timezone=True)))
    op.add_column("private_documents", sa.Column("clinical_status", sa.String(14),
                                                 nullable=False, server_default="not_applicable"))
    op.add_column("private_documents", sa.Column("clinical_reviewed_by", sa.String(36)))
    op.add_column("private_documents", sa.Column("clinical_reviewed_at", sa.DateTime(timezone=True)))
    op.create_foreign_key("fk_document_clinical_reviewer", "private_documents", "users",
                          ["clinical_reviewed_by"], ["id"])
    op.create_check_constraint("ck_document_uploader_role", "private_documents",
                               "uploaded_by_role IN ('PATIENT', 'PROFESSIONAL')")
    op.create_check_constraint("ck_document_kind", "private_documents",
                               "document_kind IN ('exam', 'other')")
    op.create_check_constraint(
        "ck_document_kind_status", "private_documents",
        "(document_kind = 'other' AND clinical_status = 'not_applicable') OR "
        "(document_kind = 'exam' AND clinical_status IN ('pending', 'validated', 'rejected'))",
    )
    op.create_check_constraint(
        "ck_document_clinical_status", "private_documents",
        "(clinical_status IN ('not_applicable', 'pending') AND clinical_reviewed_by IS NULL "
        "AND clinical_reviewed_at IS NULL) OR "
        "(clinical_status IN ('validated', 'rejected') AND clinical_reviewed_by IS NOT NULL "
        "AND clinical_reviewed_at IS NOT NULL)",
    )


def downgrade():
    op.drop_constraint("ck_document_clinical_status", "private_documents", type_="check")
    op.drop_constraint("ck_document_kind_status", "private_documents", type_="check")
    op.drop_constraint("ck_document_kind", "private_documents", type_="check")
    op.drop_constraint("ck_document_uploader_role", "private_documents", type_="check")
    op.drop_constraint("fk_document_clinical_reviewer", "private_documents", type_="foreignkey")
    for name in ("clinical_reviewed_at", "clinical_reviewed_by", "clinical_status",
                 "receipt_confirmed_at", "document_kind", "uploaded_by_role"):
        op.drop_column("private_documents", name)
