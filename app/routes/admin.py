from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import require_branch_access, require_roles
from app.models import Asset, AssetStatus, AuditLog, Booking, BookingStatus, MaintenanceWorkOrder, Payment, PaymentStatus, User, UserRole, UserStatus
from app.schemas import AuditOut, DashboardOut, UserOut
from app.services import audit, money

router = APIRouter(prefix="/admin", tags=["Administration & Analytics"])
ADMIN = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(branch_id: int | None = None, current: User = Depends(require_roles(*ADMIN)), db: Session = Depends(get_db)):
    if current.role != UserRole.SUPER_ADMIN: branch_id = current.branch_id
    asset_filter = [Asset.branch_id == branch_id] if branch_id else []
    total_assets = db.scalar(select(func.count(Asset.id)).where(*asset_filter)) or 0
    available = db.scalar(select(func.count(Asset.id)).where(*asset_filter, Asset.status == AssetStatus.AVAILABLE)) or 0
    rented = db.scalar(select(func.count(Asset.id)).where(*asset_filter, Asset.status == AssetStatus.RENTED)) or 0
    maintenance = db.scalar(select(func.count(Asset.id)).where(*asset_filter, Asset.status == AssetStatus.MAINTENANCE)) or 0
    booking_filter = [or_(Booking.pickup_branch_id == branch_id, Booking.return_branch_id == branch_id)] if branch_id else []
    active = db.scalar(select(func.count(Booking.id)).where(*booking_filter, Booking.status == BookingStatus.ACTIVE)) or 0
    now = datetime.now(timezone.utc)
    overdue = db.scalar(select(func.count(Booking.id)).where(*booking_filter, Booking.status == BookingStatus.ACTIVE, Booking.end_at < now)) or 0
    revenue_stmt = select(func.coalesce(func.sum(Payment.amount), 0)).join(Booking, Payment.booking_id == Booking.id).where(Payment.status.in_([PaymentStatus.COMPLETED, PaymentStatus.PARTIALLY_REFUNDED]), Payment.payment_type != "deposit")
    if branch_id: revenue_stmt = revenue_stmt.where(or_(Booking.pickup_branch_id == branch_id, Booking.return_branch_id == branch_id))
    revenue = money(db.scalar(revenue_stmt) or 0)
    outstanding_stmt = select(func.coalesce(func.sum(Booking.total_amount - Booking.paid_amount), 0)).where(Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.ACTIVE, BookingStatus.COMPLETED]))
    if branch_id: outstanding_stmt = outstanding_stmt.where(or_(Booking.pickup_branch_id == branch_id, Booking.return_branch_id == branch_id))
    outstanding = money(db.scalar(outstanding_stmt) or 0)
    return DashboardOut(total_assets=total_assets, available_assets=available, rented_assets=rented, maintenance_assets=maintenance, active_bookings=active, overdue_bookings=overdue, revenue=revenue, outstanding_balance=outstanding)


@router.get("/overdue-rentals")
def overdue_rentals(branch_id: int | None = None, current: User = Depends(require_roles(*ADMIN, UserRole.RENTAL_AGENT, UserRole.SUPPORT_AGENT)), db: Session = Depends(get_db)):
    if current.role != UserRole.SUPER_ADMIN and current.branch_id: branch_id = current.branch_id
    stmt = select(Booking).where(Booking.status == BookingStatus.ACTIVE, Booking.end_at < datetime.now(timezone.utc))
    if branch_id: stmt = stmt.where(or_(Booking.pickup_branch_id == branch_id, Booking.return_branch_id == branch_id))
    rows = list(db.scalars(stmt.order_by(Booking.end_at)).all())
    return [{"booking_id": b.id, "booking_number": b.booking_number, "asset_id": b.asset_id, "customer_id": b.customer_id, "due_at": b.end_at, "balance": money(b.total_amount - b.paid_amount)} for b in rows]


@router.get("/utilization")
def utilization(branch_id: int | None = None, current: User = Depends(require_roles(*ADMIN, UserRole.FLEET_MANAGER)), db: Session = Depends(get_db)):
    if current.role != UserRole.SUPER_ADMIN and current.branch_id: branch_id = current.branch_id
    stmt = select(Asset.status, func.count(Asset.id)).group_by(Asset.status)
    if branch_id: stmt = stmt.where(Asset.branch_id == branch_id)
    counts = {status.value: count for status, count in db.execute(stmt).all()}
    total = sum(counts.values())
    unavailable = counts.get("rented", 0) + counts.get("reserved", 0)
    return {"branch_id": branch_id, "total_assets": total, "status_breakdown": counts, "utilization_percent": round((unavailable / total * 100), 2) if total else 0}


@router.get("/maintenance-costs")
def maintenance_costs(branch_id: int | None = None, current: User = Depends(require_roles(*ADMIN, UserRole.FLEET_MANAGER, UserRole.ACCOUNTANT)), db: Session = Depends(get_db)):
    stmt = select(func.coalesce(func.sum(MaintenanceWorkOrder.cost), 0)).join(Asset, MaintenanceWorkOrder.asset_id == Asset.id)
    if current.role != UserRole.SUPER_ADMIN and current.branch_id: branch_id = current.branch_id
    if branch_id: stmt = stmt.where(Asset.branch_id == branch_id)
    return {"branch_id": branch_id, "maintenance_cost": money(db.scalar(stmt) or 0)}


@router.patch("/users/{user_id}/status", response_model=UserOut)
def set_user_status(user_id: int, status: UserStatus, current: User = Depends(require_roles(*ADMIN)), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user: raise HTTPException(status_code=404, detail="User not found")
    if current.role != UserRole.SUPER_ADMIN and user.branch_id != current.branch_id: raise HTTPException(status_code=403, detail="User belongs to another branch")
    if user.id == current.id and status != UserStatus.ACTIVE: raise HTTPException(status_code=409, detail="You cannot disable your own account")
    user.status = status; audit(db, current, "user.status", "user", user.id, user.branch_id, {"status": status.value}); db.commit(); db.refresh(user)
    return user


@router.get("/audit-logs", response_model=list[AuditOut])
def audit_logs(action: str | None = None, entity_type: str | None = None, branch_id: int | None = None, limit: int = Query(100, ge=1, le=500), current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    stmt = select(AuditLog)
    if current.role != UserRole.SUPER_ADMIN: branch_id = current.branch_id
    if branch_id: stmt = stmt.where(AuditLog.branch_id == branch_id)
    if action: stmt = stmt.where(AuditLog.action == action)
    if entity_type: stmt = stmt.where(AuditLog.entity_type == entity_type)
    return list(db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all())
