from datetime import datetime, timedelta, timezone
from secrets import token_hex
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user, require_roles
from app.models import RefreshToken, User, UserRole, UserStatus
from app.schemas import LoginRequest, MessageResponse, RefreshRequest, TokenPair, UserCreate, UserOut
from app.security import create_access_token, create_refresh_token, decode_token, hash_password, hash_token, verify_password
from app.services import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


def issue_tokens(db: Session, user: User, family_id: str | None = None) -> TokenPair:
    family_id = family_id or token_hex(16)
    access = create_access_token(str(user.id), user.role.value, {"branch_id": user.branch_id})
    refresh, refresh_hash, expires = create_refresh_token(str(user.id), family_id)
    db.add(RefreshToken(user_id=user.id, family_id=family_id, token_hash=refresh_hash, expires_at=expires))
    db.flush()
    return TokenPair(access_token=access, refresh_token=refresh, expires_in=settings.access_token_minutes * 60)


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: UserCreate, request: Request, db: Session = Depends(get_db)):
    if payload.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Public registration only supports customer accounts")
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(email=payload.email.lower(), full_name=payload.full_name, password_hash=hash_password(payload.password), role=UserRole.CUSTOMER, is_verified=True)
    db.add(user); db.flush()
    audit(db, user, "auth.register", "user", user.id, ip_address=request.client.host if request.client else None)
    db.commit(); db.refresh(user)
    return user


@router.post("/login", response_model=TokenPair)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    now = datetime.now(timezone.utc)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.locked_until:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            raise HTTPException(status_code=423, detail="Account is temporarily locked")
    if user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=403, detail="Account is not active")
    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.max_login_attempts:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_attempts = 0
        audit(db, user, "auth.login_failed", "user", user.id, user.branch_id, ip_address=request.client.host if request.client else None)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user.failed_login_attempts = 0; user.locked_until = None
    tokens = issue_tokens(db, user)
    audit(db, user, "auth.login", "user", user.id, user.branch_id, ip_address=request.client.host if request.client else None)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        decoded = decode_token(payload.refresh_token)
        if decoded.get("type") != "refresh": raise ValueError("invalid type")
        user_id = int(decoded["sub"]); family_id = decoded["family"]
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from exc
    token_hash = hash_token(payload.refresh_token)
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = datetime.now(timezone.utc)
    if not record:
        db.execute(update(RefreshToken).where(RefreshToken.family_id == family_id).values(revoked_at=now)); db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; token family revoked")
    expires = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if record.revoked_at or expires <= now:
        raise HTTPException(status_code=401, detail="Refresh token is revoked or expired")
    user = db.get(User, user_id)
    if not user or user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=401, detail="Account is not active")
    tokens = issue_tokens(db, user, family_id)
    record.revoked_at = now; record.replaced_by_hash = hash_token(tokens.refresh_token)
    db.commit()
    return tokens


@router.post("/logout", response_model=MessageResponse)
def logout(payload: RefreshRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(payload.refresh_token), RefreshToken.user_id == user.id))
    if record: record.revoked_at = datetime.now(timezone.utc)
    audit(db, user, "auth.logout", "user", user.id, user.branch_id); db.commit()
    return MessageResponse(message="Logged out successfully")


@router.post("/logout-all", response_model=MessageResponse)
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=datetime.now(timezone.utc)))
    audit(db, user, "auth.logout_all", "user", user.id, user.branch_id); db.commit()
    return MessageResponse(message="All sessions revoked")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/staff", response_model=UserOut, status_code=201)
def create_staff(payload: UserCreate, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    if payload.role == UserRole.CUSTOMER:
        raise HTTPException(status_code=422, detail="Use public registration for customers")
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="Email is already registered")
    if current.role != UserRole.SUPER_ADMIN and payload.branch_id != current.branch_id:
        raise HTTPException(status_code=403, detail="Managers can create staff only for their branch")
    user = User(email=payload.email.lower(), full_name=payload.full_name, password_hash=hash_password(payload.password), role=payload.role, branch_id=payload.branch_id, is_verified=True)
    db.add(user); db.flush(); audit(db, current, "staff.create", "user", user.id, payload.branch_id, {"role": payload.role.value}); db.commit(); db.refresh(user)
    return user


@router.get("/staff", response_model=list[UserOut])
def list_staff(branch_id: int | None = None, current: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MANAGER)), db: Session = Depends(get_db)):
    stmt = select(User).where(User.role != UserRole.CUSTOMER)
    if current.role != UserRole.SUPER_ADMIN: stmt = stmt.where(User.branch_id == current.branch_id)
    elif branch_id is not None: stmt = stmt.where(User.branch_id == branch_id)
    return list(db.scalars(stmt.order_by(User.full_name)).all())
