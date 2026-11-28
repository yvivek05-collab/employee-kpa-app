"""Project MM revised hierarchical structure (2026-11-28).

* mm_projects: Project Registration (Indent / PR No., SPOC, project type, sanction, basic estimate, GST category,
  dealing officer, final-freeze fields), 1:1 with the shared Project List row.
* mm_gst_rates (GST Master with revisions), mm_vendors (Vendor Master), mm_estimate_revisions (authorised revision
  of a frozen estimate), mm_chain_history (audit trail per project).
* pm_approval_values: amount_rs (₹, net of ITC) and target_date (planned date of the milestone).
* mm_at_records: vendor_id, l1_vendor_id, bid_validity_date.
* Stage Master renumbered to the 38 items: EC Meeting moves from Formulation (6A) to Stage-II (36);
  Stage-II Approval / Cost become 37 / 38; item names follow the revised structure. Keys stay, so every saved
  value stays where it was. Nothing is deleted."""
from alembic import op
import sqlalchemy as sa

revision = '20261214_mm_revised_structure'
down_revision = '20261213_pm_project_kpas'
branch_labels = None
depends_on = None

RENAMES = {
    "submission_fr_ts_eligibility": ("2", "Submission of FR, TS & Eligibility"),
    "forwarding_proposal_corporate": ("6", "Forwarding Proposal to Corporate"),
    "sanction_letter_mandate_tendering": ("13", "Issuance of Sanction Letter / Management Approval"),
    "stage1_cost": ("15", "Stage-I Cost"),
    "receipt_proposal_plant_zone_shop": ("16", "Receipt of Proposal in Plant / Zone"),
    "sending_offers_consultant_shop": ("21", "Sending Offers to Consultant / Submission"),
    "issue_ter_tar": ("23", "Issue of TBR / TAR"),
    "cec_recommendation": ("25", "CEC Recommendation, if CET constituted"),
    "letters_revised_price_ra": ("28", "Issue of Letters for Revised Price / Offer"),
    "ra_report_l1_breakup": ("30", "Submission of RA Report with L-1"),
    "stage2_approval": ("37", "Stage-II Approval"),
    "stage2_cost": ("38", "Stage-II Cost"),
}


def upgrade():
    op.create_table(
        'mm_vendors',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('gstin', sa.String(15)),
        sa.Column('msme', sa.String(3), nullable=False, server_default='No'),
        sa.Column('msme_no', sa.String(40)),
        sa.Column('contact_person', sa.String(120)),
        sa.Column('mobile', sa.String(30)),
        sa.Column('email', sa.String(254)),
        sa.Column('address', sa.Text()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(160)),
        sa.UniqueConstraint('organization_id', 'name', name='uq_mm_vendors_name'),
    )
    op.create_table(
        'mm_projects',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('sl_no', sa.Integer(), nullable=False),
        sa.Column('indent_no', sa.String(80), nullable=False),
        sa.Column('indenting_department', sa.String(160), nullable=False),
        sa.Column('spoc_department_id', sa.String(36), sa.ForeignKey('organization_nodes.id')),
        sa.Column('spoc_employee_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('project_type', sa.String(20), nullable=False),
        sa.Column('sanction_type', sa.String(30), nullable=False),
        sa.Column('basic_estimate', sa.Numeric(18, 2), nullable=False),
        sa.Column('gst_category', sa.String(80), nullable=False),
        sa.Column('received_date', sa.Date(), nullable=False),
        sa.Column('dealing_officer_id', sa.String(36), sa.ForeignKey('users.id'), index=True),
        sa.Column('final_estimate', sa.Numeric(18, 2)),
        sa.Column('final_gst_rate', sa.Numeric(5, 2)),
        sa.Column('frozen_at', sa.DateTime(timezone=True)),
        sa.Column('frozen_by', sa.String(160)),
        sa.Column('remarks', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('organization_id', 'indent_no', name='uq_mm_projects_indent'),
        sa.UniqueConstraint('organization_id', 'sl_no', name='uq_mm_projects_slno'),
        sa.CheckConstraint("project_type IN ('Plant AMR','Corporate AMR')", name='ck_mm_projects_type'),
        sa.CheckConstraint("basic_estimate >= 0", name='ck_mm_projects_estimate'),
    )
    op.create_table(
        'mm_gst_rates',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('category', sa.String(80), nullable=False),
        sa.Column('rate', sa.Numeric(5, 2), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(160), nullable=False, server_default=''),
        sa.Column('withdrawn_at', sa.DateTime(timezone=True)),
        sa.Column('withdrawn_by', sa.String(160)),
        sa.CheckConstraint("rate >= 0 AND rate <= 100", name='ck_mm_gst_rate'),
    )
    op.create_table(
        'mm_estimate_revisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False, index=True),
        sa.Column('old_value', sa.Numeric(18, 2), nullable=False),
        sa.Column('new_value', sa.Numeric(18, 2), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='Pending'),
        sa.Column('requested_by', sa.String(160), nullable=False),
        sa.Column('requested_by_id', sa.String(36)),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('decided_by', sa.String(160)),
        sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('decision_note', sa.Text()),
        sa.CheckConstraint("status IN ('Pending','Approved','Rejected')", name='ck_mm_revision_status'),
    )
    op.create_table(
        'mm_chain_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('by_id', sa.String(36)),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('action', sa.String(60), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_mm_chain_history_project', 'mm_chain_history', ['project_id'])
    op.add_column('pm_approval_values', sa.Column('amount_rs', sa.Numeric(18, 2)))
    op.add_column('pm_approval_values', sa.Column('target_date', sa.Date()))
    op.add_column('mm_at_records', sa.Column('vendor_id', sa.String(36), sa.ForeignKey('mm_vendors.id')))
    op.add_column('mm_at_records', sa.Column('l1_vendor_id', sa.String(36), sa.ForeignKey('mm_vendors.id')))
    op.add_column('mm_at_records', sa.Column('bid_validity_date', sa.Date()))

    # Stage Master: the 38 items of the revised structure (same keys, so saved values are untouched).
    steps = sa.table('pm_workflow_steps', sa.column('key', sa.String), sa.column('no', sa.String), sa.column('name', sa.String),
                     sa.column('stage_key', sa.String), sa.column('sort', sa.Integer), sa.column('system', sa.Boolean),
                     sa.column('organization_id', sa.String))
    for key, (no, name) in RENAMES.items():
        op.execute(steps.update().where(steps.c.key == key).values(no=no, name=name))
    bind = op.get_bind()
    for org_id, sort in bind.execute(sa.text(
            "SELECT organization_id, sort FROM pm_workflow_steps WHERE key = 'sending_proposal_stage2_approval'")).all():
        bind.execute(sa.text("UPDATE pm_workflow_steps SET stage_key = 'stage2', no = '36', name = 'EC Meeting', sort = :s "
                             "WHERE organization_id = :o AND key = 'ec_meeting_stage1'"), {"s": (sort or 0) + 5, "o": org_id})
    bind.execute(sa.text("UPDATE pm_workflow_steps SET system = :t WHERE key IN ('firming_up_cost', 'uploading_nit', 'opening_offers', "
                         "'reverse_auction_revised_price', 'ra_report_l1_breakup')"), {"t": True})


def downgrade():
    op.drop_column('mm_at_records', 'bid_validity_date')
    op.drop_column('mm_at_records', 'l1_vendor_id')
    op.drop_column('mm_at_records', 'vendor_id')
    op.drop_column('pm_approval_values', 'target_date')
    op.drop_column('pm_approval_values', 'amount_rs')
    op.drop_index('ix_mm_chain_history_project', 'mm_chain_history')
    op.drop_table('mm_chain_history')
    op.drop_table('mm_estimate_revisions')
    op.drop_table('mm_gst_rates')
    op.drop_table('mm_projects')
    op.drop_table('mm_vendors')
