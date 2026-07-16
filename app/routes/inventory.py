from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import get_current_user, require_branch_access, require_roles
from app.models import Asset, AssetCategory, AssetStatus, Branch, Coupon, RatePlan, User, UserRole
from app.schemas import (
    AssetCreate, AssetOut, AssetUpdate, AvailabilityRequest, BranchCreate, BranchOut, BranchUpdate,
    CategoryCreate, CategoryOut, CouponCreate, CouponOut, QuoteRequest, QuoteResponse,
    RatePlanCreate, RatePlanOut,
)
from app.services import asset_has_conflict, audit, calculate_quote

router = APIRouter(tags=["Branches & Rental Inventory"])
MANAGEMENT = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER)


@router.post("/branches", response_model=BranchOut, status_code=201)
def create_branch(payload: BranchCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN)), db: Session = Depends(get_db)):
    if db.scalar(select(Branch).where(Branch.code == payload.code.upper())):
        raise HTTPException(status_code=409, detail="Branch code already exists")
    data = payload.model_dump(); data["code"] = payload.code.upper()
    branch = Branch(**data)
    db.add(branch); db.flush(); audit(db, current, "branch.create", "branch", branch.id, branch.id); db.commit(); db.refresh(branch)
    return branch


@router.get("/branches", response_model=list[BranchOut])
def list_branches(active_only: bool = True, db: Session = Depends(get_db)):
    stmt = select(Branch)
    if active_only: stmt = stmt.where(Branch.is_active.is_(True))
    return list(db.scalars(stmt.order_by(Branch.city, Branch.name)).all())


@router.get("/branches/{branch_id}", response_model=BranchOut)
def get_branch(branch_id: int, db: Session = Depends(get_db)):
    branch = db.get(Branch, branch_id)
    if not branch: raise HTTPException(status_code=404, detail="Branch not found")
    return branch


@router.patch("/branches/{branch_id}", response_model=BranchOut)
def update_branch(branch_id: int, payload: BranchUpdate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    branch = db.get(Branch, branch_id)
    if not branch: raise HTTPException(status_code=404, detail="Branch not found")
    require_branch_access(branch_id, current)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(branch, key, value)
    audit(db, current, "branch.update", "branch", branch.id, branch.id); db.commit(); db.refresh(branch)
    return branch


@router.post("/asset-categories", response_model=CategoryOut, status_code=201)
def create_category(payload: CategoryCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.FLEET_MANAGER)), db: Session = Depends(get_db)):
    if db.scalar(select(AssetCategory).where(AssetCategory.code == payload.code.upper())):
        raise HTTPException(status_code=409, detail="Category code already exists")
    data = payload.model_dump(); data["code"] = payload.code.upper()
    category = AssetCategory(**data)
    db.add(category); db.flush(); audit(db, current, "category.create", "asset_category", category.id, current.branch_id); db.commit(); db.refresh(category)
    return category


@router.get("/asset-categories", response_model=list[CategoryOut])
def list_categories(asset_type: str | None = None, active_only: bool = True, db: Session = Depends(get_db)):
    stmt = select(AssetCategory)
    if asset_type: stmt = stmt.where(AssetCategory.asset_type == asset_type)
    if active_only: stmt = stmt.where(AssetCategory.is_active.is_(True))
    return list(db.scalars(stmt.order_by(AssetCategory.asset_type, AssetCategory.name)).all())


@router.patch("/asset-categories/{category_id}/status", response_model=CategoryOut)
def set_category_status(category_id: int, is_active: bool, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.FLEET_MANAGER)), db: Session = Depends(get_db)):
    category = db.get(AssetCategory, category_id)
    if not category: raise HTTPException(status_code=404, detail="Category not found")
    category.is_active = is_active; audit(db, current, "category.status", "asset_category", category.id, current.branch_id, {"is_active": is_active}); db.commit(); db.refresh(category)
    return category


@router.post("/assets", response_model=AssetOut, status_code=201)
def create_asset(payload: AssetCreate, current: User = Depends(require_roles(*MANAGEMENT)), db: Session = Depends(get_db)):
    require_branch_access(payload.branch_id, current)
    if not db.get(Branch, payload.branch_id): raise HTTPException(status_code=404, detail="Branch not found")
    if not db.get(AssetCategory, payload.category_id): raise HTTPException(status_code=404, detail="Asset category not found")
    if db.scalar(select(Asset).where(Asset.asset_code == payload.asset_code.upper())): raise HTTPException(status_code=409, detail="Asset code already exists")
    data = payload.model_dump(); data["asset_code"] = payload.asset_code.upper()
    asset = Asset(**data)
    db.add(asset); db.flush(); audit(db, current, "asset.create", "asset", asset.id, asset.branch_id); db.commit(); db.refresh(asset)
    return asset


@router.get("/assets", response_model=list[AssetOut])
def list_assets(
    branch_id: int | None = None, category_id: int | None = None, status: AssetStatus | None = None,
    q: str | None = None, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Asset)
    if branch_id: stmt = stmt.where(Asset.branch_id == branch_id)
    if category_id: stmt = stmt.where(Asset.category_id == category_id)
    if status: stmt = stmt.where(Asset.status == status)
    if q:
        term = f"%{q}%"; stmt = stmt.where(or_(Asset.asset_code.ilike(term), Asset.name.ilike(term), Asset.manufacturer.ilike(term), Asset.model.ilike(term)))
    return list(db.scalars(stmt.order_by(Asset.name).offset(offset).limit(limit)).all())


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: int, db: Session = Depends(get_db)):
    asset = db.get(Asset, asset_id)
    if not asset: raise HTTPException(status_code=404, detail="Asset not found")
    return asset


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def update_asset(asset_id: int, payload: AssetUpdate, current: User = Depends(require_roles(*MANAGEMENT)), db: Session = Depends(get_db)):
    asset = db.get(Asset, asset_id)
    if not asset: raise HTTPException(status_code=404, detail="Asset not found")
    require_branch_access(asset.branch_id, current)
    if payload.branch_id is not None: require_branch_access(payload.branch_id, current)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(asset, key, value)
    audit(db, current, "asset.update", "asset", asset.id, asset.branch_id); db.commit(); db.refresh(asset)
    return asset


@router.post("/rate-plans", response_model=RatePlanOut, status_code=201)
def create_rate_plan(payload: RatePlanCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER)), db: Session = Depends(get_db)):
    if payload.branch_id: require_branch_access(payload.branch_id, current)
    if not db.get(AssetCategory, payload.category_id): raise HTTPException(status_code=404, detail="Asset category not found")
    if db.scalar(select(RatePlan).where(RatePlan.code == payload.code.upper())): raise HTTPException(status_code=409, detail="Rate-plan code already exists")
    data = payload.model_dump(); data["code"] = payload.code.upper()
    plan = RatePlan(**data)
    db.add(plan); db.flush(); audit(db, current, "rate_plan.create", "rate_plan", plan.id, plan.branch_id or current.branch_id); db.commit(); db.refresh(plan)
    return plan


@router.get("/rate-plans", response_model=list[RatePlanOut])
def list_rate_plans(category_id: int | None = None, branch_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(RatePlan).where(RatePlan.is_active.is_(True))
    if category_id: stmt = stmt.where(RatePlan.category_id == category_id)
    if branch_id: stmt = stmt.where(or_(RatePlan.branch_id == branch_id, RatePlan.branch_id.is_(None)))
    return list(db.scalars(stmt.order_by(RatePlan.name)).all())


@router.patch("/rate-plans/{plan_id}/status", response_model=RatePlanOut)
def set_rate_plan_status(plan_id: int, is_active: bool, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.FLEET_MANAGER)), db: Session = Depends(get_db)):
    plan = db.get(RatePlan, plan_id)
    if not plan: raise HTTPException(status_code=404, detail="Rate plan not found")
    if plan.branch_id: require_branch_access(plan.branch_id, current)
    plan.is_active = is_active; audit(db, current, "rate_plan.status", "rate_plan", plan.id, plan.branch_id, {"is_active": is_active}); db.commit(); db.refresh(plan)
    return plan


@router.post("/coupons", response_model=CouponOut, status_code=201)
def create_coupon(payload: CouponCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    if db.scalar(select(Coupon).where(Coupon.code == payload.code.upper())): raise HTTPException(status_code=409, detail="Coupon already exists")
    data = payload.model_dump(); data["code"] = payload.code.upper()
    coupon = Coupon(**data)
    db.add(coupon); db.flush(); audit(db, current, "coupon.create", "coupon", coupon.id, current.branch_id); db.commit(); db.refresh(coupon)
    return coupon


@router.get("/coupons", response_model=list[CouponOut])
def list_coupons(current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER, UserRole.RENTAL_AGENT)), db: Session = Depends(get_db)):
    return list(db.scalars(select(Coupon).order_by(Coupon.created_at.desc())).all())


@router.patch("/coupons/{coupon_id}/status", response_model=CouponOut)
def set_coupon_status(coupon_id: int, is_active: bool, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    coupon = db.get(Coupon, coupon_id)
    if not coupon: raise HTTPException(status_code=404, detail="Coupon not found")
    coupon.is_active = is_active; audit(db, current, "coupon.status", "coupon", coupon.id, current.branch_id, {"is_active": is_active}); db.commit(); db.refresh(coupon)
    return coupon


@router.post("/availability", response_model=list[AssetOut])
def check_availability(payload: AvailabilityRequest, db: Session = Depends(get_db)):
    if payload.end_at <= payload.start_at: raise HTTPException(status_code=422, detail="End time must be after start time")
    stmt = select(Asset).where(Asset.branch_id == payload.branch_id, Asset.is_active.is_(True), Asset.status.notin_([AssetStatus.MAINTENANCE, AssetStatus.DAMAGED, AssetStatus.RETIRED]))
    if payload.category_id: stmt = stmt.where(Asset.category_id == payload.category_id)
    assets = list(db.scalars(stmt.order_by(Asset.name)).all())
    return [asset for asset in assets if not asset_has_conflict(db, asset.id, payload.start_at, payload.end_at)]


@router.post("/quotes", response_model=QuoteResponse)
def quote(payload: QuoteRequest, db: Session = Depends(get_db)):
    asset = db.get(Asset, payload.asset_id); plan = db.get(RatePlan, payload.rate_plan_id)
    if not asset or not plan: raise HTTPException(status_code=404, detail="Asset or rate plan not found")
    if asset_has_conflict(db, asset.id, payload.start_at, payload.end_at): raise HTTPException(status_code=409, detail="Asset is unavailable for the requested time")
    q = calculate_quote(db, asset, plan, payload.start_at, payload.end_at, payload.coupon_code)
    branch = db.get(Branch, asset.branch_id)
    return QuoteResponse(duration_units=q["units"], base_amount=q["base_amount"], discount_amount=q["discount_amount"], tax_amount=q["tax_amount"], deposit_amount=q["deposit_amount"], total_amount=q["total_amount"], currency=branch.currency if branch else "USD")
