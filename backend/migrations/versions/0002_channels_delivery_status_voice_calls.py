"""channels, delivery status, voice calls

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22 17:35:59.123576
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('voice_calls',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('shipment_id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.String(length=32), nullable=True),
    sa.Column('ndr_event_id', sa.Integer(), nullable=True),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('attempt', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('external_id', sa.String(length=64), nullable=True),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('script', sa.Text(), nullable=False),
    sa.Column('error', sa.String(length=300), nullable=True),
    sa.Column('digits', sa.String(length=10), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ),
    sa.ForeignKeyConstraint(['ndr_event_id'], ['ndr_events.id'], ),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('external_id')
    )
    op.create_index(op.f('ix_voice_calls_conversation_id'), 'voice_calls', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_voice_calls_created_at'), 'voice_calls', ['created_at'], unique=False)
    op.create_index(op.f('ix_voice_calls_shipment_id'), 'voice_calls', ['shipment_id'], unique=False)
    op.create_index(op.f('ix_voice_calls_status'), 'voice_calls', ['status'], unique=False)
    op.create_index(op.f('ix_voice_calls_tenant_id'), 'voice_calls', ['tenant_id'], unique=False)
    op.add_column('brands', sa.Column('voice_calls_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False))
    op.add_column('conversations', sa.Column('channel', sa.String(length=20), server_default='web', nullable=False))
    op.add_column('messages', sa.Column('external_id', sa.String(length=128), nullable=True))
    op.add_column('messages', sa.Column('delivery_status', sa.String(length=20), nullable=True))
    op.add_column('messages', sa.Column('delivery_error', sa.String(length=300), nullable=True))
    op.add_column('messages', sa.Column('send_attempts', sa.Integer(), server_default='0', nullable=False))
    op.create_index(op.f('ix_messages_delivery_status'), 'messages', ['delivery_status'], unique=False)
    with op.batch_alter_table('messages') as batch:
        batch.create_unique_constraint('uq_messages_external_id', ['external_id'])


def downgrade() -> None:
    with op.batch_alter_table('messages') as batch:
        batch.drop_constraint('uq_messages_external_id', type_='unique')
    op.drop_index(op.f('ix_messages_delivery_status'), table_name='messages')
    op.drop_column('messages', 'send_attempts')
    op.drop_column('messages', 'delivery_error')
    op.drop_column('messages', 'delivery_status')
    op.drop_column('messages', 'external_id')
    op.drop_column('conversations', 'channel')
    op.drop_column('brands', 'voice_calls_enabled')
    op.drop_index(op.f('ix_voice_calls_tenant_id'), table_name='voice_calls')
    op.drop_index(op.f('ix_voice_calls_status'), table_name='voice_calls')
    op.drop_index(op.f('ix_voice_calls_shipment_id'), table_name='voice_calls')
    op.drop_index(op.f('ix_voice_calls_created_at'), table_name='voice_calls')
    op.drop_index(op.f('ix_voice_calls_conversation_id'), table_name='voice_calls')
    op.drop_table('voice_calls')
