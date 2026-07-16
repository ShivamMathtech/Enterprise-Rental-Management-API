from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import get_current_user, require_branch_access, require_roles
from app.models import Asset, AssetCategory, AssetStatus, Booking, BookingStatus, Branch, Coupon, Customer, RatePlan, User, UserRole
from app.schemas import BookingCreate, BookingOut, CancelBookingRequest, MessageResponse
from app.services import asset_has_conflict, audit, calculate_quote, money, new_booking_number

router = APIRouter(prefix="/bookings", tags=["Bookings"])
OPERATIONS = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.SUPPORT_AGENT)


def get_booking_or_404(db: Session, booking_id: int) -> Booking:
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    return booking


def authorize_booking(db: Session, booking: Booking, user: User, write: bool = False):
    if user.role == UserRole.CUSTOMER:
        customer = db.scalar(select(Customer).where(Customer.user_id == user.id))
        if not customer or booking.customer_id != customer.id: raise HTTPException(status_code=403, detail="Access denied")
        if write and booking.status not in [BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]: raise HTTPException(status_code=409, detail="Booking can no longer be modified")
    elif user.role != UserRole.SUPER_ADMIN and user.branch_id not in (None, booking.pickup_branch_id, booking.return_branch_id):
        raise HTTPException(status_code=403, detail="Booking belongs to another branch")


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(payload: BookingCreate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.get(Customer, payload.customer_id); asset = db.get(Asset, payload.asset_id); plan = db.get(RatePlan, payload.rate_plan_id)
    if not customer or not asset or not plan: raise HTTPException(status_code=404, detail="Customer, asset or rate plan not found")
    if current.role == UserRole.CUSTOMER and customer.user_id != current.id: raise HTTPException(status_code=403, detail="Customers can book only for themselves")
    if customer.is_blacklisted: raise HTTPException(status_code=403, detail="Customer is blacklisted")
    category = db.get(AssetCategory, asset.category_id)
    if category and category.requires_license:
        today = datetime.now(timezone.utc).date()
        if not customer.license_number or not customer.license_expiry or customer.license_expiry < today:
            raise HTTPException(status_code=422, detail="A valid rental license is required")
    if asset.branch_id != payload.pickup_branch_id: raise HTTPException(status_code=422, detail="Asset is not located at pickup branch")
    if not db.get(Branch, payload.return_branch_id): raise HTTPException(status_code=404, detail="Return branch not found")
    if asset_has_conflict(db, asset.id, payload.start_at, payload.end_at): raise HTTPException(status_code=409, detail="Asset is unavailable for the requested time")
    q = calculate_quote(db, asset, plan, payload.start_at, payload.end_at, payload.coupon_code)
    branch = db.get(Branch, payload.pickup_branch_id)
    booking = Booking(
        booking_number=new_booking_number(), customer_id=customer.id, asset_id=asset.id, rate_plan_id=plan.id,
        pickup_branch_id=payload.pickup_branch_id, return_branch_id=payload.return_branch_id,
        start_at=payload.start_at, end_at=payload.end_at, status=BookingStatus.PENDING_PAYMENT,
        currency=branch.currency if branch else "USD", base_amount=q["base_amount"], discount_amount=q["discount_amount"],
        tax_amount=q["tax_amount"], deposit_amount=q["deposit_amount"], total_amount=q["total_amount"],
        coupon_code=payload.coupon_code.upper() if payload.coupon_code else None, notes=payload.notes, created_by_id=current.id,
    )
    if q["coupon"]: q["coupon"].used_count += 1
    db.add(booking); db.flush(); audit(db, current, "booking.create", "booking", booking.id, booking.pickup_branch_id, {"booking_number": booking.booking_number}); db.commit(); db.refresh(booking)
    return booking


@router.get("", response_model=list[BookingOut])
def list_bookings(status: BookingStatus | None = None, branch_id: int | None = None, customer_id: int | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Booking)
    if current.role == UserRole.CUSTOMER:
        customer = db.scalar(select(Customer).where(Customer.user_id == current.id))
        if not customer: return []
        stmt = stmt.where(Booking.customer_id == customer.id)
    elif current.role != UserRole.SUPER_ADMIN and current.branch_id:
        stmt = stmt.where(or_(Booking.pickup_branch_id == current.branch_id, Booking.return_branch_id == current.branch_id))
    elif branch_id:
        stmt = stmt.where(or_(Booking.pickup_branch_id == branch_id, Booking.return_branch_id == branch_id))
    if status: stmt = stmt.where(Booking.status == status)
    if customer_id: stmt = stmt.where(Booking.customer_id == customer_id)
    return list(db.scalars(stmt.order_by(Booking.created_at.desc()).offset(offset).limit(limit)).all())


@router.get("/{booking_id}", response_model=BookingOut)
def get_booking(booking_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id); authorize_booking(db, booking, current); return booking


@router.post("/{booking_id}/confirm", response_model=BookingOut)
def confirm_booking(booking_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id); authorize_booking(db, booking, current, True)
    if booking.status != BookingStatus.PENDING_PAYMENT: raise HTTPException(status_code=409, detail="Only pending bookings can be confirmed")
    if booking.paid_amount < booking.total_amount: raise HTTPException(status_code=409, detail="Rental amount has not been paid in full")
    if booking.deposit_held < booking.deposit_amount: raise HTTPException(status_code=409, detail="Security deposit has not been held")
    if asset_has_conflict(db, booking.asset_id, booking.start_at, booking.end_at, booking.id): raise HTTPException(status_code=409, detail="Asset is no longer available")
    booking.status = BookingStatus.CONFIRMED
    asset = db.get(Asset, booking.asset_id)
    if asset and asset.status == AssetStatus.AVAILABLE: asset.status = AssetStatus.RESERVED
    audit(db, current, "booking.confirm", "booking", booking.id, booking.pickup_branch_id); db.commit(); db.refresh(booking)
    return booking


@router.post("/{booking_id}/cancel", response_model=BookingOut)
def cancel_booking(booking_id: int, payload: CancelBookingRequest, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id); authorize_booking(db, booking, current, True)
    if booking.status not in [BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED]: raise HTTPException(status_code=409, detail="Booking cannot be cancelled in its current state")
    booking.status = BookingStatus.CANCELLED; booking.cancellation_reason = payload.reason
    asset = db.get(Asset, booking.asset_id)
    if asset and asset.status == AssetStatus.RESERVED: asset.status = AssetStatus.AVAILABLE
    audit(db, current, "booking.cancel", "booking", booking.id, booking.pickup_branch_id, {"reason": payload.reason}); db.commit(); db.refresh(booking)
    return booking


@router.post("/{booking_id}/extend", response_model=BookingOut)
def extend_booking(booking_id: int, new_end_at: datetime, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id); authorize_booking(db, booking, current, True)
    if booking.status not in [BookingStatus.CONFIRMED, BookingStatus.ACTIVE]: raise HTTPException(status_code=409, detail="Only confirmed or active bookings can be extended")
    if new_end_at <= booking.end_at: raise HTTPException(status_code=422, detail="New end time must be later")
    if asset_has_conflict(db, booking.asset_id, booking.end_at, new_end_at, booking.id): raise HTTPException(status_code=409, detail="Asset has another booking in the extension period")
    asset = db.get(Asset, booking.asset_id); plan = db.get(RatePlan, booking.rate_plan_id)
    q = calculate_quote(db, asset, plan, booking.start_at, new_end_at, None)
    booking.end_at = new_end_at; booking.base_amount = q["base_amount"]; booking.tax_amount = q["tax_amount"]; booking.total_amount = money(q["total_amount"] + booking.late_fee + booking.damage_amount)
    audit(db, current, "booking.extend", "booking", booking.id, booking.pickup_branch_id, {"new_end_at": new_end_at.isoformat()}); db.commit(); db.refresh(booking)
    return booking


@router.post("/{booking_id}/no-show", response_model=BookingOut)
def mark_no_show(booking_id: int, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT)), db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id); require_branch_access(booking.pickup_branch_id, current)
    if booking.status != BookingStatus.CONFIRMED: raise HTTPException(status_code=409, detail="Only confirmed bookings can be marked no-show")
    booking.status = BookingStatus.NO_SHOW
    asset = db.get(Asset, booking.asset_id)
    if asset and asset.status == AssetStatus.RESERVED: asset.status = AssetStatus.AVAILABLE
    audit(db, current, "booking.no_show", "booking", booking.id, booking.pickup_branch_id); db.commit(); db.refresh(booking)
    return booking
