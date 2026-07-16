from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from secrets import token_hex
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.models import AuditLog, Asset, AssetStatus, Booking, BookingStatus, Coupon, RatePlan, User

TWOPLACES = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def audit(db: Session, actor: User | None, action: str, entity_type: str, entity_id: int | None = None, branch_id: int | None = None, details: dict | None = None, ip_address: str | None = None):
    db.add(AuditLog(actor_id=actor.id if actor else None, action=action, entity_type=entity_type, entity_id=entity_id, branch_id=branch_id, details=details or {}, ip_address=ip_address))


def duration_units(start_at: datetime, end_at: datetime, billing_unit: str) -> int:
    if end_at <= start_at:
        raise HTTPException(status_code=422, detail="Return time must be after pickup time")
    seconds = (end_at - start_at).total_seconds()
    if billing_unit == "hour":
        return max(1, ceil(seconds / 3600))
    if billing_unit == "week":
        return max(1, ceil(seconds / (7 * 86400)))
    return max(1, ceil(seconds / 86400))


def asset_has_conflict(db: Session, asset_id: int, start_at: datetime, end_at: datetime, exclude_booking_id: int | None = None) -> bool:
    stmt = select(Booking.id).where(
        Booking.asset_id == asset_id,
        Booking.status.in_([BookingStatus.PENDING_PAYMENT, BookingStatus.CONFIRMED, BookingStatus.ACTIVE]),
        Booking.start_at < end_at,
        Booking.end_at > start_at,
    )
    if exclude_booking_id:
        stmt = stmt.where(Booking.id != exclude_booking_id)
    return db.scalar(stmt.limit(1)) is not None


def calculate_quote(db: Session, asset: Asset, rate_plan: RatePlan, start_at: datetime, end_at: datetime, coupon_code: str | None = None) -> dict:
    if not asset.is_active or asset.status in [AssetStatus.MAINTENANCE, AssetStatus.DAMAGED, AssetStatus.RETIRED]:
        raise HTTPException(status_code=409, detail="Asset is not rentable")
    if rate_plan.category_id != asset.category_id:
        raise HTTPException(status_code=422, detail="Rate plan does not apply to this asset category")
    units = duration_units(start_at, end_at, rate_plan.billing_unit)
    if units < rate_plan.min_duration_units or (rate_plan.max_duration_units and units > rate_plan.max_duration_units):
        raise HTTPException(status_code=422, detail="Rental duration is outside rate plan limits")
    base = money(rate_plan.base_rate * units)
    discount = Decimal("0.00")
    coupon = None
    now = datetime.now(timezone.utc)
    if coupon_code:
        coupon = db.scalar(select(Coupon).where(Coupon.code == coupon_code.upper(), Coupon.is_active.is_(True)))
        if not coupon:
            raise HTTPException(status_code=422, detail="Coupon is invalid")
        if coupon.valid_from and coupon.valid_from.replace(tzinfo=coupon.valid_from.tzinfo or timezone.utc) > now:
            raise HTTPException(status_code=422, detail="Coupon is not active yet")
        if coupon.valid_to and coupon.valid_to.replace(tzinfo=coupon.valid_to.tzinfo or timezone.utc) < now:
            raise HTTPException(status_code=422, detail="Coupon has expired")
        if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
            raise HTTPException(status_code=422, detail="Coupon usage limit reached")
        if base < coupon.minimum_amount:
            raise HTTPException(status_code=422, detail="Booking amount is below coupon minimum")
        discount = money(base * coupon.discount_value / 100) if coupon.discount_type == "percentage" else money(coupon.discount_value)
        if coupon.max_discount is not None:
            discount = min(discount, money(coupon.max_discount))
        discount = min(discount, base)
    taxable = base - discount
    tax = money(taxable * rate_plan.tax_rate / 100)
    total = money(taxable + tax)
    return {"units": units, "base_amount": base, "discount_amount": discount, "tax_amount": tax, "deposit_amount": money(rate_plan.deposit_amount), "total_amount": total, "coupon": coupon}


def new_booking_number() -> str:
    return f"RNT-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{token_hex(4).upper()}"
