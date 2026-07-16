from datetime import date, datetime, timedelta, timezone
from sqlalchemy import select
from app.celery_app import celery_app
from app.database import SessionLocal
from app.models import Asset, Booking, BookingStatus

@celery_app.task(name="rentals.find_overdue_bookings")
def find_overdue_bookings():
    db = SessionLocal()
    try:
        rows = db.scalars(select(Booking).where(Booking.status == BookingStatus.ACTIVE, Booking.end_at < datetime.now(timezone.utc))).all()
        return [{"booking_id": row.id, "booking_number": row.booking_number, "customer_id": row.customer_id} for row in rows]
    finally:
        db.close()

@celery_app.task(name="rentals.find_service_due_assets")
def find_service_due_assets(days: int = 7):
    db = SessionLocal()
    try:
        due = date.today() + timedelta(days=days)
        rows = db.scalars(select(Asset).where(Asset.next_service_date.is_not(None), Asset.next_service_date <= due, Asset.is_active.is_(True))).all()
        return [{"asset_id": row.id, "asset_code": row.asset_code, "next_service_date": row.next_service_date.isoformat()} for row in rows]
    finally:
        db.close()
