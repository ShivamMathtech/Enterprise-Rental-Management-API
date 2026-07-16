from secrets import token_hex
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import get_current_user, require_roles
from app.models import Customer, User, UserRole
from app.schemas import CustomerCreate, CustomerOut, CustomerUpdate
from app.services import audit

router = APIRouter(prefix="/customers", tags=["Customers"])
STAFF = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT, UserRole.SUPPORT_AGENT)


def customer_visible(customer: Customer, user: User) -> bool:
    return user.role in STAFF or customer.user_id == user.id


@router.post("", response_model=CustomerOut, status_code=201)
def create_customer(payload: CustomerCreate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current.role == UserRole.CUSTOMER:
        if payload.user_id not in (None, current.id): raise HTTPException(status_code=403, detail="Customers can create only their own profile")
        if db.scalar(select(Customer).where(Customer.user_id == current.id)): raise HTTPException(status_code=409, detail="Customer profile already exists")
        payload.user_id = current.id
    if payload.user_id and db.scalar(select(Customer).where(Customer.user_id == payload.user_id)): raise HTTPException(status_code=409, detail="User already has a customer profile")
    customer = Customer(**payload.model_dump(), customer_number=f"CUS-{token_hex(5).upper()}")
    db.add(customer); db.flush(); audit(db, current, "customer.create", "customer", customer.id, current.branch_id); db.commit(); db.refresh(customer)
    return customer


@router.get("", response_model=list[CustomerOut])
def list_customers(q: str | None = None, blacklisted: bool | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), current: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    stmt = select(Customer)
    if q:
        term = f"%{q}%"; stmt = stmt.where(or_(Customer.customer_number.ilike(term), Customer.first_name.ilike(term), Customer.last_name.ilike(term), Customer.email.ilike(term), Customer.phone.ilike(term)))
    if blacklisted is not None: stmt = stmt.where(Customer.is_blacklisted == blacklisted)
    return list(db.scalars(stmt.order_by(Customer.created_at.desc()).offset(offset).limit(limit)).all())


@router.get("/me", response_model=CustomerOut)
def my_customer_profile(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.scalar(select(Customer).where(Customer.user_id == current.id))
    if not customer: raise HTTPException(status_code=404, detail="Customer profile not found")
    return customer


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if not customer: raise HTTPException(status_code=404, detail="Customer not found")
    if not customer_visible(customer, current): raise HTTPException(status_code=403, detail="Access denied")
    return customer


@router.patch("/{customer_id}", response_model=CustomerOut)
def update_customer(customer_id: int, payload: CustomerUpdate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if not customer: raise HTTPException(status_code=404, detail="Customer not found")
    if not customer_visible(customer, current): raise HTTPException(status_code=403, detail="Access denied")
    data = payload.model_dump(exclude_unset=True)
    if current.role == UserRole.CUSTOMER:
        for restricted in ["risk_score", "is_blacklisted", "notes"]: data.pop(restricted, None)
    for key, value in data.items(): setattr(customer, key, value)
    audit(db, current, "customer.update", "customer", customer.id, current.branch_id, {"fields": list(data)}); db.commit(); db.refresh(customer)
    return customer
