from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.dependencies import require_branch_access, require_roles
from app.models import (
    Asset, AssetStatus, Booking, BookingStatus, Charge, DamageClaim, DamageClaimStatus,
    Inspection, InspectionType, MaintenanceStatus, MaintenanceWorkOrder, RatePlan, User, UserRole,
)
from app.schemas import (
    BookingOut, ChargeCreate, ChargeOut, DamageClaimCreate, DamageClaimOut, DamageClaimReview,
    InspectionOut, MaintenanceCreate, MaintenanceOut, MaintenanceUpdate, PickupRequest, ReturnRequest,
)
from app.services import audit, duration_units, money

router = APIRouter(tags=["Rental Operations"])
settings = get_settings()
PICKUP_ROLES = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT)
FLEET_ROLES = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER, UserRole.MAINTENANCE_TECH)


@router.post("/bookings/{booking_id}/pickup", response_model=BookingOut)
def pickup(booking_id: int, payload: PickupRequest, current: User = Depends(require_roles(*PICKUP_ROLES)), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    require_branch_access(booking.pickup_branch_id, current)
    if booking.status != BookingStatus.CONFIRMED: raise HTTPException(status_code=409, detail="Booking must be confirmed before pickup")
    if booking.paid_amount < booking.total_amount or booking.deposit_held < booking.deposit_amount: raise HTTPException(status_code=409, detail="Outstanding rental payment or deposit")
    if db.scalar(select(Inspection).where(Inspection.booking_id == booking.id, Inspection.inspection_type == InspectionType.PICKUP)): raise HTTPException(status_code=409, detail="Pickup inspection already exists")
    asset = db.get(Asset, booking.asset_id)
    inspection = Inspection(booking_id=booking.id, asset_id=booking.asset_id, inspection_type=InspectionType.PICKUP, meter_value=payload.meter_value, fuel_or_charge_level=payload.fuel_or_charge_level, condition_grade=payload.condition_grade, checklist=payload.checklist, photos=payload.photos, notes=payload.notes, inspected_by_id=current.id)
    db.add(inspection); booking.status = BookingStatus.ACTIVE; booking.actual_pickup_at = datetime.now(timezone.utc); booking.pickup_meter = payload.meter_value; asset.status = AssetStatus.RENTED; asset.meter_value = payload.meter_value
    audit(db, current, "rental.pickup", "booking", booking.id, booking.pickup_branch_id); db.commit(); db.refresh(booking)
    return booking


@router.post("/bookings/{booking_id}/return", response_model=BookingOut)
def return_asset(booking_id: int, payload: ReturnRequest, current: User = Depends(require_roles(*PICKUP_ROLES)), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    require_branch_access(booking.return_branch_id, current)
    if booking.status != BookingStatus.ACTIVE: raise HTTPException(status_code=409, detail="Only active rentals can be returned")
    if booking.pickup_meter is not None and payload.meter_value < booking.pickup_meter: raise HTTPException(status_code=422, detail="Return meter cannot be below pickup meter")
    if db.scalar(select(Inspection).where(Inspection.booking_id == booking.id, Inspection.inspection_type == InspectionType.RETURN)): raise HTTPException(status_code=409, detail="Return inspection already exists")
    now = datetime.now(timezone.utc); plan = db.get(RatePlan, booking.rate_plan_id); asset = db.get(Asset, booking.asset_id)
    inspection = Inspection(booking_id=booking.id, asset_id=booking.asset_id, inspection_type=InspectionType.RETURN, meter_value=payload.meter_value, fuel_or_charge_level=payload.fuel_or_charge_level, condition_grade=payload.condition_grade, checklist=payload.checklist, photos=payload.photos, notes=payload.notes, inspected_by_id=current.id)
    db.add(inspection)
    scheduled_end = booking.end_at if booking.end_at.tzinfo else booking.end_at.replace(tzinfo=timezone.utc)
    grace_end = scheduled_end + timedelta(minutes=settings.grace_period_minutes)
    if now > grace_end:
        late_units = duration_units(scheduled_end, now, plan.billing_unit)
        booking.late_fee = money(late_units * plan.late_fee_per_unit)
        if booking.late_fee > 0: db.add(Charge(booking_id=booking.id, charge_type="late_fee", description=f"Late return: {late_units} {plan.billing_unit}(s)", amount=booking.late_fee, created_by_id=current.id))
    usage = money(payload.meter_value - (booking.pickup_meter or Decimal("0")))
    if plan.included_units > 0 and usage > plan.included_units and plan.excess_unit_rate > 0:
        excess = money((usage - plan.included_units) * plan.excess_unit_rate)
        db.add(Charge(booking_id=booking.id, charge_type="excess_usage", description=f"Excess usage: {usage - plan.included_units} {asset.meter_unit}", amount=excess, created_by_id=current.id))
        booking.total_amount = money(booking.total_amount + excess)
    booking.total_amount = money(booking.total_amount + booking.late_fee); booking.status = BookingStatus.COMPLETED; booking.actual_return_at = now; booking.return_meter = payload.meter_value
    asset.meter_value = payload.meter_value; asset.branch_id = booking.return_branch_id
    asset.status = AssetStatus.DAMAGED if payload.condition_grade.lower() in ["poor", "damaged"] else AssetStatus.AVAILABLE
    audit(db, current, "rental.return", "booking", booking.id, booking.return_branch_id, {"condition": payload.condition_grade}); db.commit(); db.refresh(booking)
    return booking


@router.get("/bookings/{booking_id}/inspections", response_model=list[InspectionOut])
def list_inspections(booking_id: int, current: User = Depends(require_roles(*PICKUP_ROLES, UserRole.FLEET_MANAGER, UserRole.MAINTENANCE_TECH, UserRole.SUPPORT_AGENT)), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    return list(db.scalars(select(Inspection).where(Inspection.booking_id == booking_id).order_by(Inspection.created_at)).all())


@router.post("/bookings/{booking_id}/charges", response_model=ChargeOut, status_code=201)
def add_charge(booking_id: int, payload: ChargeCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.ACCOUNTANT)), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    charge = Charge(booking_id=booking.id, **payload.model_dump(), created_by_id=current.id)
    booking.total_amount = money(booking.total_amount + payload.amount)
    db.add(charge); db.flush(); audit(db, current, "charge.create", "charge", charge.id, booking.return_branch_id); db.commit(); db.refresh(charge)
    return charge


@router.get("/bookings/{booking_id}/charges", response_model=list[ChargeOut])
def list_charges(booking_id: int, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.ACCOUNTANT, UserRole.SUPPORT_AGENT)), db: Session = Depends(get_db)):
    if not db.get(Booking, booking_id): raise HTTPException(status_code=404, detail="Booking not found")
    return list(db.scalars(select(Charge).where(Charge.booking_id == booking_id).order_by(Charge.created_at)).all())


@router.post("/maintenance", response_model=MaintenanceOut, status_code=201)
def create_maintenance(payload: MaintenanceCreate, current: User = Depends(require_roles(*FLEET_ROLES)), db: Session = Depends(get_db)):
    asset = db.get(Asset, payload.asset_id)
    if not asset: raise HTTPException(status_code=404, detail="Asset not found")
    require_branch_access(asset.branch_id, current)
    order = MaintenanceWorkOrder(**payload.model_dump(), created_by_id=current.id)
    if order.blocks_rental: asset.status = AssetStatus.MAINTENANCE
    db.add(order); db.flush(); audit(db, current, "maintenance.create", "maintenance", order.id, asset.branch_id); db.commit(); db.refresh(order)
    return order


@router.get("/maintenance", response_model=list[MaintenanceOut])
def list_maintenance(asset_id: int | None = None, status: MaintenanceStatus | None = None, current: User = Depends(require_roles(*FLEET_ROLES)), db: Session = Depends(get_db)):
    stmt = select(MaintenanceWorkOrder)
    if asset_id: stmt = stmt.where(MaintenanceWorkOrder.asset_id == asset_id)
    if status: stmt = stmt.where(MaintenanceWorkOrder.status == status)
    return list(db.scalars(stmt.order_by(MaintenanceWorkOrder.created_at.desc())).all())


@router.patch("/maintenance/{work_order_id}", response_model=MaintenanceOut)
def update_maintenance(work_order_id: int, payload: MaintenanceUpdate, current: User = Depends(require_roles(*FLEET_ROLES)), db: Session = Depends(get_db)):
    order = db.get(MaintenanceWorkOrder, work_order_id)
    if not order: raise HTTPException(status_code=404, detail="Work order not found")
    asset = db.get(Asset, order.asset_id); require_branch_access(asset.branch_id, current)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(order, key, value)
    if order.status == MaintenanceStatus.COMPLETED:
        order.completed_at = datetime.now(timezone.utc)
        if asset.status == AssetStatus.MAINTENANCE: asset.status = AssetStatus.AVAILABLE
    elif order.blocks_rental and order.status not in [MaintenanceStatus.COMPLETED, MaintenanceStatus.CANCELLED]: asset.status = AssetStatus.MAINTENANCE
    audit(db, current, "maintenance.update", "maintenance", order.id, asset.branch_id, {"status": order.status.value}); db.commit(); db.refresh(order)
    return order


@router.post("/damage-claims", response_model=DamageClaimOut, status_code=201)
def create_damage_claim(payload: DamageClaimCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.FLEET_MANAGER, UserRole.SUPPORT_AGENT)), db: Session = Depends(get_db)):
    booking = db.get(Booking, payload.booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    claim = DamageClaim(booking_id=booking.id, asset_id=booking.asset_id, description=payload.description, estimated_amount=payload.estimated_amount, evidence=payload.evidence, created_by_id=current.id)
    asset = db.get(Asset, booking.asset_id); asset.status = AssetStatus.DAMAGED
    db.add(claim); db.flush(); audit(db, current, "damage_claim.create", "damage_claim", claim.id, booking.return_branch_id); db.commit(); db.refresh(claim)
    return claim


@router.get("/damage-claims", response_model=list[DamageClaimOut])
def list_damage_claims(status: DamageClaimStatus | None = None, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER, UserRole.ACCOUNTANT, UserRole.SUPPORT_AGENT)), db: Session = Depends(get_db)):
    stmt = select(DamageClaim)
    if status: stmt = stmt.where(DamageClaim.status == status)
    return list(db.scalars(stmt.order_by(DamageClaim.created_at.desc())).all())


@router.patch("/damage-claims/{claim_id}", response_model=DamageClaimOut)
def review_damage_claim(claim_id: int, payload: DamageClaimReview, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER, UserRole.ACCOUNTANT)), db: Session = Depends(get_db)):
    claim = db.get(DamageClaim, claim_id)
    if not claim: raise HTTPException(status_code=404, detail="Damage claim not found")
    claim.status = payload.status; claim.approved_amount = payload.approved_amount; claim.reviewed_by_id = current.id
    booking = db.get(Booking, claim.booking_id)
    if payload.status == DamageClaimStatus.APPROVED:
        delta = money(payload.approved_amount - booking.damage_amount); booking.damage_amount = money(payload.approved_amount); booking.total_amount = money(booking.total_amount + delta)
        if delta > 0: db.add(Charge(booking_id=booking.id, charge_type="damage", description=f"Approved damage claim #{claim.id}", amount=delta, created_by_id=current.id))
    audit(db, current, "damage_claim.review", "damage_claim", claim.id, booking.return_branch_id, {"status": payload.status.value}); db.commit(); db.refresh(claim)
    return claim
