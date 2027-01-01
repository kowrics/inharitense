"""SQLAlchemy 2.x mapped schema. UUID IDs are native in PostgreSQL and canonical strings in SQLite.
Names retained from V11 intentionally so established query/report contracts are stable.
"""
import secrets
import threading
import time
import uuid
from sqlalchemy import (Column, Integer, String, Text, Numeric, Date, DateTime, JSON, ForeignKey,
                        UniqueConstraint, CheckConstraint, Index, text)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import declarative_base
from sqlalchemy.types import TypeDecorator

Base = declarative_base()
class UUIDKey(TypeDecorator):
    impl = String(36)
    cache_ok = True
    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(UUID(as_uuid=False)) if dialect.name == "postgresql" else dialect.type_descriptor(String(36))
    def process_bind_param(self, value, dialect):
        return str(uuid.UUID(str(value))) if value is not None else None
    def process_result_value(self, value, dialect):
        return str(value) if value is not None else None

# Monotonic UUIDv7-compatible IDs: time prefix for chronological locality,
# random tail for cross-process uniqueness. UUIDs do not confer authorization.
_lock = threading.Lock()
_last_ms = -1
_counter = 0
def new_id():
    global _last_ms, _counter
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms <= _last_ms:
            ms = _last_ms
            _counter += 1
            if _counter >= 4096:
                ms += 1
                _counter = 0
        else:
            _counter = 0
        _last_ms = ms
        value = (ms << 80) | (7 << 76) | (_counter << 64) | (2 << 62) | secrets.randbits(62)
    return str(uuid.UUID(int=value))

JSONValue = JSON().with_variant(JSONB(), "postgresql")

class User(Base):
    __tablename__ = 'users'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    name = Column(Text, nullable=False)
    email = Column(Text, nullable=False, unique=True)
    password_hash = Column(Text, nullable=False)
    role = Column(Text, nullable=False)
    department = Column(Text)
    active = Column(Integer, nullable=False, server_default=text('1'))
    created_at = Column(DateTime, nullable=False)
    last_login = Column(DateTime)
    phone = Column(Text, nullable=False, server_default=text("''"))
    auth_version = Column(Integer, nullable=False, server_default=text('0'))
    must_change_password = Column(Integer, nullable=False, server_default=text('0'))
    reset_requested_at = Column(DateTime)
    __table_args__ = (CheckConstraint('active IN (0,1)', name='ck_users_0'), CheckConstraint('must_change_password IN (0,1)', name='ck_users_1'),)

class Inventory(Base):
    __tablename__ = 'inventory'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    item_no = Column(Text, nullable=False, unique=True)
    code = Column(Text, unique=True)
    name = Column(Text, nullable=False)
    category = Column(Text, nullable=False)
    unit = Column(Text, nullable=False)
    qty = Column(Integer, nullable=False, server_default=text('0'))
    max_qty = Column(Integer, nullable=False, server_default=text('1'))
    min_qty = Column(Integer, nullable=False, server_default=text('0'))
    cost = Column(Numeric(18, 2), nullable=False, server_default=text('0'))
    vendor = Column(Text)
    custodian = Column(Text)
    condition = Column(Text, server_default=text("'Good'"))
    received_date = Column(Date)
    expiry = Column(Date)
    times_out = Column(Integer, server_default=text('0'))
    updated_at = Column(DateTime, nullable=False)
    location = Column(Text, nullable=False, server_default=text("''"))
    image_path = Column(Text, nullable=False, server_default=text("''"))
    useful_life_years = Column(Integer)
    lifecycle_status = Column(Text, nullable=False, server_default=text("''"))
    category_id = Column(UUIDKey(), ForeignKey("category_settings.id"), nullable=True)
    gl_category = Column(Text)
    description = Column(Text)
    year_acquired = Column(Integer)
    deleted_at = Column(DateTime)
    deleted_by = Column(UUIDKey(), ForeignKey("users.id"))
    deletion_reason = Column(Text)
    __table_args__ = (CheckConstraint('qty >= 0', name='ck_inventory_0'), CheckConstraint('min_qty >= 0', name='ck_inventory_1'), CheckConstraint('max_qty >= 1', name='ck_inventory_2'), CheckConstraint('min_qty <= max_qty', name='ck_inventory_3'), CheckConstraint('cost >= 0', name='ck_inventory_4'),)

class Movement(Base):
    __tablename__ = 'movements'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    movement_type = Column(Text, nullable=False)
    quantity = Column(Integer, nullable=False)
    note = Column(Text)
    by_user = Column(UUIDKey(), ForeignKey("users.id"))
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_movements_0'), CheckConstraint("movement_type IN ('in','out')", name='ck_movements_1'),)

class StockRequest(Base):
    __tablename__ = 'requests'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    request_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    purpose = Column(Text)
    requester_id = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    status = Column(Text, nullable=False)
    purchasing_note = Column(Text)
    hr_note = Column(Text)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    purchasing_by = Column(UUIDKey(), ForeignKey("users.id"))
    purchasing_at = Column(DateTime)
    hr_by = Column(UUIDKey(), ForeignKey("users.id"))
    hr_at = Column(DateTime)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_requests_0'),)

class Vendor(Base):
    __tablename__ = 'vendors'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    name = Column(Text, nullable=False, unique=True)
    category = Column(Text)
    supplies = Column(Text)
    status = Column(Text, server_default=text("'Active'"))
    contact = Column(Text)
    email = Column(Text)
    updated_at = Column(DateTime)

class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    user_id = Column(UUIDKey(), ForeignKey("users.id"))
    action = Column(Text, nullable=False)
    item_no = Column(Text)
    created_at = Column(DateTime, nullable=False)

class Notification(Base):
    __tablename__ = 'notifications'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    recipient_role = Column(Text)
    recipient_user = Column(UUIDKey(), ForeignKey("users.id"))
    title = Column(Text)
    message = Column(Text)
    kind = Column(Text)
    read_flag = Column(Integer, server_default=text('0'))
    created_at = Column(DateTime, nullable=False)
    target_url = Column(Text)
    dedupe_key = Column(String(256), unique=True)

class Assignment(Base):
    __tablename__ = 'assignments'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    assignment_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    employee_id = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    notes = Column(Text)
    assigned_by = Column(UUIDKey(), ForeignKey("users.id"))
    assigned_at = Column(DateTime, nullable=False)
    status = Column(Text, nullable=False)
    signature_name = Column(Text)
    acknowledged_at = Column(DateTime)
    department = Column(Text)
    signature_data = Column(Text)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_assignments_0'),)

class PhysicalAudit(Base):
    __tablename__ = 'physical_audits'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    audit_no = Column(Text, nullable=False, unique=True)
    title = Column(Text, nullable=False)
    department = Column(Text)
    category = Column(Text)
    assigned_to = Column(UUIDKey(), ForeignKey("users.id"))
    status = Column(Text, nullable=False)
    draft_saved_at = Column(DateTime)
    draft_revision = Column(Integer, nullable=False, server_default=text('0'))
    created_at = Column(DateTime, nullable=False)
    finalized_at = Column(DateTime)
    created_by = Column(UUIDKey(), ForeignKey("users.id"))
    draft_saved_by = Column(UUIDKey(), ForeignKey("users.id"))

class AuditCount(Base):
    __tablename__ = 'audit_counts'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    audit_id = Column(UUIDKey(), ForeignKey("physical_audits.id"), nullable=False)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    expected_qty = Column(Integer, nullable=False)
    actual_qty = Column(Integer)
    notes = Column(Text)
    draft_qty = Column(Integer)
    draft_notes = Column(Text)
    status = Column(Text, nullable=False, server_default=text("'Pending'"))
    __table_args__ = (UniqueConstraint('audit_id', 'inventory_id'),)

class Adjustment(Base):
    __tablename__ = 'adjustments'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    reference_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    expected_qty = Column(Integer, nullable=False)
    proposed_qty = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    requester_id = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    requested_at = Column(DateTime, nullable=False)
    status = Column(Text, nullable=False)
    decision_by = Column(UUIDKey(), ForeignKey("users.id"))
    decision_note = Column(Text)
    decided_at = Column(DateTime)
    __table_args__ = (CheckConstraint('expected_qty >= 0', name='ck_adjustments_0'), CheckConstraint('proposed_qty >= 0', name='ck_adjustments_1'),)

class Disposal(Base):
    __tablename__ = 'disposals'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    reference_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    requester_id = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    requested_at = Column(DateTime, nullable=False)
    status = Column(Text, nullable=False)
    decision_by = Column(UUIDKey(), ForeignKey("users.id"))
    decision_note = Column(Text)
    decided_at = Column(DateTime)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_disposals_0'),)

class Requisition(Base):
    __tablename__ = 'requisitions'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    pr_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"))
    description = Column(Text, nullable=False)
    quantity = Column(Integer, nullable=False)
    needed_by = Column(Date)
    justification = Column(Text)
    prepared_by = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False)
    status = Column(Text, nullable=False)
    approval_note = Column(Text)
    approved_by = Column(UUIDKey(), ForeignKey("users.id"))
    approved_at = Column(DateTime)
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_requisitions_0'),)

class PurchaseOrder(Base):
    __tablename__ = 'purchase_orders'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    po_no = Column(Text, nullable=False, unique=True)
    requisition_id = Column(UUIDKey(), ForeignKey("requisitions.id"), nullable=False, unique=True)
    vendor_id = Column(UUIDKey(), ForeignKey("vendors.id"), nullable=False)
    requested_quantity = Column(Integer, nullable=False)
    received_qty = Column(Integer, nullable=False, server_default=text('0'))
    unit_cost = Column(Numeric(18, 2), nullable=False)
    notes = Column(Text)
    status = Column(Text, nullable=False)
    created_by = Column(UUIDKey(), ForeignKey("users.id"))
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint('requested_quantity > 0', name='ck_purchase_orders_0'), CheckConstraint('received_qty >= 0', name='ck_purchase_orders_1'), CheckConstraint('received_qty <= requested_quantity', name='ck_purchase_orders_2'), CheckConstraint('unit_cost >= 0', name='ck_purchase_orders_3'),)

class Receipt(Base):
    __tablename__ = 'receipts'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    receipt_no = Column(Text, nullable=False, unique=True)
    order_id = Column(UUIDKey(), ForeignKey("purchase_orders.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    accepted_qty = Column(Integer, nullable=False)
    rejected_qty = Column(Integer, nullable=False)
    condition_notes = Column(Text)
    received_at = Column(DateTime, nullable=False)
    received_by = Column(UUIDKey(), ForeignKey("users.id"))
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_receipts_0'), CheckConstraint('accepted_qty >= 0', name='ck_receipts_1'), CheckConstraint('rejected_qty >= 0', name='ck_receipts_2'), CheckConstraint('accepted_qty + rejected_qty = quantity', name='ck_receipts_3'),)

class Transfer(Base):
    __tablename__ = 'transfers'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    reference_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    kind = Column(Text, nullable=False)
    from_department = Column(Text, nullable=False)
    to_department = Column(Text, nullable=False)
    notes = Column(Text)
    requester_id = Column(UUIDKey(), ForeignKey("users.id"))
    requested_at = Column(DateTime, nullable=False)
    status = Column(Text, nullable=False)
    confirmed_by = Column(UUIDKey(), ForeignKey("users.id"))
    completed_at = Column(DateTime)
    from_employee = Column(UUIDKey(), ForeignKey("users.id"))
    to_employee = Column(UUIDKey(), ForeignKey("users.id"))
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_transfers_0'),)

class Maintenance(Base):
    __tablename__ = 'maintenance'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    reference_no = Column(Text, nullable=False, unique=True)
    inventory_id = Column(UUIDKey(), ForeignKey("inventory.id"), nullable=False)
    kind = Column(Text, nullable=False)
    condition_before = Column(Text)
    condition_after = Column(Text, nullable=False)
    performed_on = Column(Date, nullable=False)
    cost = Column(Numeric(18, 2), nullable=False)
    description = Column(Text, nullable=False)
    recorded_by = Column(UUIDKey(), ForeignKey("users.id"))
    recorded_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint('cost >= 0', name='ck_maintenance_0'),)

class MaintenanceDraft(Base):
    __tablename__ = 'maintenance_drafts'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    owner = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    title = Column(Text, nullable=False)
    payload = Column(JSONValue, nullable=False)
    updated_at = Column(DateTime, nullable=False)

class ImportBatch(Base):
    __tablename__ = 'import_batches'
    batch_id = Column(UUIDKey(), primary_key=True, default=new_id)
    owner = Column(UUIDKey(), ForeignKey("users.id"), nullable=False)
    payload = Column(JSONValue, nullable=False)
    created_at = Column(DateTime, nullable=False)
    status = Column(Text, server_default=text("'Pending'"), nullable=False)
    row_count = Column(Integer, server_default=text("0"), nullable=False)
    error_count = Column(Integer, server_default=text("0"), nullable=False)

class CategorySetting(Base):
    __tablename__ = 'category_settings'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(100), unique=True, nullable=False)
    gl_category = Column(String(50))
    active = Column(Integer, nullable=False, server_default=text("1"))

class ForecastDemoMovement(Base):
    __tablename__ = 'forecast_demo_movements'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    demo_key = Column(String(50), nullable=False)
    inventory_id = Column(UUIDKey(), ForeignKey('inventory.id'), nullable=False)
    quantity = Column(Integer, nullable=False)
    note = Column(Text)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (UniqueConstraint('demo_key','inventory_id','created_at'), CheckConstraint('quantity >= 0'))

class RequestSubmissionEvent(Base):
    __tablename__ = 'request_submission_events'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    user_id = Column(UUIDKey(), ForeignKey('users.id'), nullable=False)
    request_id = Column(UUIDKey(), ForeignKey('requests.id'), nullable=False)
    submitted_at = Column(DateTime, nullable=False)
    __table_args__ = (UniqueConstraint('request_id'),)

class InventoryDeletionLog(Base):
    __tablename__ = 'inventory_deletion_logs'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    inventory_id = Column(UUIDKey(), ForeignKey('inventory.id'), nullable=False)
    item_no = Column(Text, nullable=False)
    item_name = Column(Text, nullable=False)
    deleted_by = Column(UUIDKey(), ForeignKey('users.id'), nullable=False)
    deleted_by_name = Column(Text, nullable=False)
    deleted_at = Column(DateTime, nullable=False)
    reason = Column(Text, nullable=False)
    item_snapshot = Column(JSONValue, nullable=False)
    related_counts = Column(JSONValue, nullable=False)

class AssetUnit(Base):
    """Individual equipment register; distinct from bulk stock quantity."""
    __tablename__ = 'asset_units'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    inventory_id = Column(UUIDKey(), ForeignKey('inventory.id'), nullable=False)
    asset_tag = Column(String(100), nullable=False, unique=True)
    serial_no = Column(String(100), unique=True)
    status = Column(String(30), nullable=False, server_default=text("'Available'"))
    custodian_id = Column(UUIDKey(), ForeignKey('users.id'))
    location = Column(String(120))
    notes = Column(Text)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint("status IN ('Available','Assigned','Maintenance','Retired')"),)

class LoginThrottle(Base):
    __tablename__ = 'login_throttle'
    key = Column(String(64), primary_key=True)
    failures = Column(Integer, nullable=False, server_default=text("0"))
    blocked_until = Column(Numeric(24, 6), nullable=False, server_default=text("0"))
    last_seen = Column(Numeric(24, 6), nullable=False)

# Useful FK indexes; application lists use chronological timestamp, not UUID order.
for table in Base.metadata.tables.values():
    for col in table.columns:
        if col.foreign_keys and not col.unique:
            Index('ix_'+table.name+'_'+col.name, col)
Index('ix_movement_time', Movement.created_at)
Index('ix_request_status', StockRequest.status)
Index('ix_notification_role', Notification.recipient_role, Notification.read_flag)
Index('ix_inventory_category', Inventory.category)
Index('ix_inventory_item_lower', __import__('sqlalchemy').func.lower(Inventory.item_no), unique=True)
Index('ix_inventory_name_lower', __import__('sqlalchemy').func.lower(Inventory.name), unique=True)
Index('ix_inventory_code_lower', __import__('sqlalchemy').func.lower(Inventory.code), unique=True)
Index('ix_user_email_lower', __import__('sqlalchemy').func.lower(User.email), unique=True)

MODELS = {m.local_table.name:m.class_ for m in Base.registry.mappers}

class InventoryLocation(Base):
    __tablename__ = 'inventory_locations'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    inventory_id = Column(UUIDKey(), ForeignKey('inventory.id'), nullable=False, index=True)
    location = Column(String(120), nullable=False)
    location_key = Column(String(240), nullable=False)
    quantity = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint('inventory_id','location_key'), CheckConstraint('quantity > 0'))

class LocationMovement(Base):
    __tablename__ = 'location_movements'
    id = Column(UUIDKey(), primary_key=True, default=new_id)
    inventory_id = Column(UUIDKey(), ForeignKey('inventory.id'), nullable=False, index=True)
    transfer_id = Column(UUIDKey(), ForeignKey('transfers.id'), unique=True)
    source = Column(String(120))
    destination = Column(String(120))
    quantity = Column(Integer, nullable=False)
    kind = Column(String(30), nullable=False)
    note = Column(Text)
    user_id = Column(UUIDKey(), ForeignKey('users.id'))
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint('quantity > 0'), CheckConstraint('source IS NOT NULL OR destination IS NOT NULL'))

MODELS.update({m.local_table.name:m.class_ for m in Base.registry.mappers})
