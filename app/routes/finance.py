from decimal import Decimal
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import get_current_user, require_roles
from app.models import Booking, Customer, Payment, PaymentStatus, Refund, User, UserRole
from app.schemas import MessageResponse, PaymentCreate, PaymentOut, RefundCreate, RefundOut
from app.services import audit, money

router = APIRouter(tags=["Payments & Deposits"])
FINANCE = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.ACCOUNTANT)


def can_access_booking(db: Session, booking: Booking, user: User) -> bool:
    if user.role == UserRole.CUSTOMER:
        customer = db.scalar(select(Customer).where(Customer.user_id == user.id))
        return bool(customer and customer.id == booking.customer_id)
    return user.role in [UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.ACCOUNTANT, UserRole.SUPPORT_AGENT]


@router.post("/bookings/{booking_id}/payments", response_model=PaymentOut, status_code=201)
def create_payment(
    booking_id: int, payload: PaymentCreate,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    existing = db.scalar(select(Payment).where(Payment.idempotency_key == idempotency_key))
    if existing: return existing
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    if not can_access_booking(db, booking, current): raise HTTPException(status_code=403, detail="Access denied")
    if payload.payment_type not in ["rental", "deposit", "charge"]: raise HTTPException(status_code=422, detail="payment_type must be rental, deposit or charge")
    if payload.payment_type == "deposit" and payload.amount > booking.deposit_amount - booking.deposit_held:
        raise HTTPException(status_code=422, detail="Deposit payment exceeds remaining deposit")
    if payload.payment_type in ["rental", "charge"] and payload.amount > booking.total_amount - booking.paid_amount:
        raise HTTPException(status_code=422, detail="Payment exceeds outstanding booking balance")
    payment = Payment(booking_id=booking.id, idempotency_key=idempotency_key, payment_type=payload.payment_type, method=payload.method, status=PaymentStatus.COMPLETED, amount=payload.amount, currency=booking.currency, provider_reference=payload.provider_reference, metadata_json=payload.metadata)
    if payload.payment_type == "deposit": booking.deposit_held = money(booking.deposit_held + payload.amount)
    else: booking.paid_amount = money(booking.paid_amount + payload.amount)
    db.add(payment); db.flush(); audit(db, current, "payment.complete", "payment", payment.id, booking.pickup_branch_id, {"amount": str(payload.amount), "type": payload.payment_type}); db.commit(); db.refresh(payment)
    return payment


@router.get("/bookings/{booking_id}/payments", response_model=list[PaymentOut])
def list_payments(booking_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    if not can_access_booking(db, booking, current): raise HTTPException(status_code=403, detail="Access denied")
    return list(db.scalars(select(Payment).where(Payment.booking_id == booking_id).order_by(Payment.created_at)).all())


@router.post("/refunds", response_model=RefundOut, status_code=201)
def create_refund(payload: RefundCreate, current: User = Depends(require_roles(*FINANCE)), db: Session = Depends(get_db)):
    payment = db.get(Payment, payload.payment_id)
    if not payment or payment.status not in [PaymentStatus.COMPLETED, PaymentStatus.PARTIALLY_REFUNDED]: raise HTTPException(status_code=404, detail="Refundable payment not found")
    refunded = db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.payment_id == payment.id)) or Decimal("0")
    if payload.amount > payment.amount - refunded: raise HTTPException(status_code=422, detail="Refund exceeds refundable amount")
    booking = db.get(Booking, payment.booking_id)
    refund = Refund(payment_id=payment.id, booking_id=booking.id, amount=payload.amount, reason=payload.reason, processed_by_id=current.id)
    total_refunded = money(refunded + payload.amount)
    payment.status = PaymentStatus.REFUNDED if total_refunded >= payment.amount else PaymentStatus.PARTIALLY_REFUNDED
    if payment.payment_type == "deposit": booking.deposit_held = max(Decimal("0"), money(booking.deposit_held - payload.amount))
    else: booking.paid_amount = max(Decimal("0"), money(booking.paid_amount - payload.amount))
    db.add(refund); db.flush(); audit(db, current, "refund.complete", "refund", refund.id, booking.return_branch_id, {"amount": str(payload.amount)}); db.commit(); db.refresh(refund)
    return refund


@router.get("/bookings/{booking_id}/refunds", response_model=list[RefundOut])
def list_refunds(booking_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    if not can_access_booking(db, booking, current): raise HTTPException(status_code=403, detail="Access denied")
    return list(db.scalars(select(Refund).where(Refund.booking_id == booking_id).order_by(Refund.created_at)).all())


@router.post("/bookings/{booking_id}/settle-deposit")
def settle_deposit(booking_id: int, current: User = Depends(require_roles(*FINANCE)), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking: raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status.value != "completed": raise HTTPException(status_code=409, detail="Deposit can be settled only after return")
    outstanding = max(Decimal("0"), money(booking.total_amount - booking.paid_amount))
    applied = min(outstanding, booking.deposit_held)
    released = money(booking.deposit_held - applied)
    booking.paid_amount = money(booking.paid_amount + applied); booking.deposit_held = Decimal("0")
    audit(db, current, "deposit.settle", "booking", booking.id, booking.return_branch_id, {"applied": str(applied), "released": str(released)}); db.commit()
    return {"booking_id": booking.id, "applied_to_balance": applied, "released_to_customer": released, "remaining_balance": money(booking.total_amount - booking.paid_amount)}
