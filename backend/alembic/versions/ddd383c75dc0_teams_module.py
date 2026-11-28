"""Alembic revision template."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from uuid import uuid4

revision: str = 'ddd383c75dc0'
down_revision: Union[str, None] = '4c009a3f9b75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if 'teams' not in tables:
        op.create_table('teams',
    sa.Column('id', mysql.BINARY(length=16), nullable=False),
    sa.Column('organization_id', mysql.BINARY(length=16), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=24), server_default='active', nullable=False),
    sa.Column('created_by_membership_id', mysql.BINARY(length=16), nullable=False),
    sa.Column('lead_membership_id', mysql.BINARY(length=16), nullable=True),
    sa.Column('created_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('updated_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), nullable=True),
    sa.CheckConstraint("status IN ('active','archived')", name='ck_teams_status'),
    sa.ForeignKeyConstraint(['organization_id', 'created_by_membership_id'], ['organization_memberships.organization_id', 'organization_memberships.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_teams_org_id'),
    sa.UniqueConstraint('organization_id', 'name', name='uq_teams_org_name')
        )
    if 'ix_teams_org_status' not in {i['name'] for i in sa.inspect(bind).get_indexes('teams')}:
        op.create_index('ix_teams_org_status', 'teams', ['organization_id', 'status'], unique=False)
    if 'team_memberships' not in tables:
        op.create_table('team_memberships',
    sa.Column('id', mysql.BINARY(length=16), nullable=False),
    sa.Column('organization_id', mysql.BINARY(length=16), nullable=False),
    sa.Column('team_id', mysql.BINARY(length=16), nullable=False),
    sa.Column('organization_membership_id', mysql.BINARY(length=16), nullable=False),
    sa.Column('status', sa.String(length=24), server_default='active', nullable=False),
    sa.Column('created_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('updated_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), nullable=True),
    sa.CheckConstraint("status IN ('active','removed')", name='ck_team_memberships_status'),
    sa.ForeignKeyConstraint(['organization_id', 'organization_membership_id'], ['organization_memberships.organization_id', 'organization_memberships.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'team_id'], ['teams.organization_id', 'teams.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_team_memberships_org_id'),
    sa.UniqueConstraint('organization_id', 'team_id', 'organization_membership_id', name='uq_team_memberships_team_member')
        )
    if 'ix_team_memberships_org_member_status' not in {i['name'] for i in sa.inspect(bind).get_indexes('team_memberships')}:
        op.create_index('ix_team_memberships_org_member_status', 'team_memberships', ['organization_id', 'organization_membership_id', 'status'], unique=False)
    team_fks = {fk['name'] for fk in sa.inspect(bind).get_foreign_keys('teams')}
    if 'fk_teams_eligible_lead' not in team_fks:
        op.create_foreign_key(
            'fk_teams_eligible_lead', 'teams', 'team_memberships',
            ['organization_id', 'id', 'lead_membership_id'],
            ['organization_id', 'team_id', 'organization_membership_id'],
            ondelete='RESTRICT',
        )
    # Backfill the new baseline team.read permission for existing tenants.
    connection = bind
    permission_id = connection.execute(sa.text(
        "SELECT id FROM permissions WHERE permission_key='teams.read'"
    )).scalar()
    if permission_id is None:
        candidate_id = uuid4().bytes
        connection.execute(sa.text(
            "INSERT INTO permissions (id, permission_key, description) "
            "VALUES (:id, 'teams.read', 'Read team metadata and memberships')"
        ), {"id": candidate_id})
        permission_id = connection.execute(sa.text(
            "SELECT id FROM permissions WHERE permission_key='teams.read'"
        )).scalar_one()
    role_rows = connection.execute(sa.text(
        "SELECT organization_id, id FROM roles WHERE name IN ('Owner','Admin','Manager','Employee')"
    )).all()
    for row in role_rows:
        connection.execute(sa.text(
            "INSERT IGNORE INTO role_permissions (organization_id, role_id, permission_id) "
            "VALUES (:organization_id, :role_id, :permission_id)"
        ), {"organization_id": row[0], "role_id": row[1], "permission_id": permission_id})


def downgrade() -> None:
    op.drop_constraint('fk_teams_eligible_lead', 'teams', type_='foreignkey')
    connection = op.get_bind()
    connection.execute(sa.text(
        "DELETE rp FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id "
        "WHERE p.permission_key = 'teams.read'"
    ))
    connection.execute(sa.text("DELETE FROM permissions WHERE permission_key = 'teams.read'"))
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index('ix_team_memberships_org_member_status', table_name='team_memberships')
    op.drop_table('team_memberships')
    op.drop_index('ix_teams_org_status', table_name='teams')
    op.drop_table('teams')
    # ### end Alembic commands ###
