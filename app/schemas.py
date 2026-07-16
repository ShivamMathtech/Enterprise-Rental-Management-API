from datetime import date, datetime
from decimal import Decimal
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.models import AssetStatus, BookingStatus, DamageClaimStatus, InspectionType, MaintenanceStatus, PaymentMethod, PaymentStatus, UserRole, UserStatus

class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

class MessageResponse(BaseModel):
    message: str

class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.CUSTOMER
    branch_id: int | None = None

class UserOut(ORMModel):
    id: int; email: EmailStr; full_name: str; role: UserRole; status: UserStatus; branch_id: int | None; is_verified: bool; created_at: datetime

class LoginRequest(BaseModel):
    email: EmailStr; password: str

class RefreshRequest(BaseModel):
    refresh_token: str

class TokenPair(BaseModel):
    access_token: str; refresh_token: str; token_type: str = "bearer"; expires_in: int

class BranchCreate(BaseModel):
    code: str; name: str; address: str; city: str; state: str; country: str; postal_code: str; phone: str; email: EmailStr; timezone: str = "UTC"; currency: str = "USD"

class BranchUpdate(BaseModel):
    name: str | None = None; address: str | None = None; city: str | None = None; phone: str | None = None; email: EmailStr | None = None; is_active: bool | None = None

class BranchOut(ORMModel):
    id: int; code: str; name: str; address: str; city: str; state: str; country: str; postal_code: str; phone: str; email: EmailStr; timezone: str; currency: str; is_active: bool

class CustomerCreate(BaseModel):
    user_id: int | None = None; first_name: str; last_name: str; email: EmailStr; phone: str; date_of_birth: date | None = None; address: str | None = None; identity_type: str | None = None; identity_number: str | None = None; license_number: str | None = None; license_expiry: date | None = None; notes: str | None = None

class CustomerUpdate(BaseModel):
    phone: str | None = None; address: str | None = None; identity_type: str | None = None; identity_number: str | None = None; license_number: str | None = None; license_expiry: date | None = None; risk_score: int | None = Field(default=None, ge=0, le=100); is_blacklisted: bool | None = None; notes: str | None = None

class CustomerOut(ORMModel):
    id: int; user_id: int | None; customer_number: str; first_name: str; last_name: str; email: EmailStr; phone: str; date_of_birth: date | None; address: str | None; license_number: str | None; license_expiry: date | None; risk_score: int; is_blacklisted: bool; created_at: datetime

class CategoryCreate(BaseModel):
    code: str; name: str; asset_type: str = "equipment"; description: str | None = None; requires_license: bool = False; default_deposit: Decimal = Field(default=0, ge=0)

class CategoryOut(ORMModel):
    id: int; code: str; name: str; asset_type: str; description: str | None; requires_license: bool; default_deposit: Decimal; is_active: bool

class AssetCreate(BaseModel):
    branch_id: int; category_id: int; asset_code: str; name: str; manufacturer: str | None = None; model: str | None = None; serial_number: str | None = None; registration_number: str | None = None; year: int | None = Field(default=None, ge=1900, le=2100); meter_value: Decimal = Field(default=0, ge=0); meter_unit: str = "hours"; replacement_value: Decimal = Field(default=0, ge=0); attributes: dict[str, Any] = Field(default_factory=dict); next_service_date: date | None = None; next_service_meter: Decimal | None = None

class AssetUpdate(BaseModel):
    branch_id: int | None = None; name: str | None = None; status: AssetStatus | None = None; meter_value: Decimal | None = Field(default=None, ge=0); attributes: dict[str, Any] | None = None; next_service_date: date | None = None; next_service_meter: Decimal | None = None; is_active: bool | None = None

class AssetOut(ORMModel):
    id: int; branch_id: int; category_id: int; asset_code: str; name: str; manufacturer: str | None; model: str | None; serial_number: str | None; registration_number: str | None; year: int | None; status: AssetStatus; meter_value: Decimal; meter_unit: str; replacement_value: Decimal; attributes: dict; next_service_date: date | None; next_service_meter: Decimal | None; is_active: bool

class RatePlanCreate(BaseModel):
    category_id: int; branch_id: int | None = None; code: str; name: str; billing_unit: str = Field(default="day", pattern="^(hour|day|week)$"); base_rate: Decimal = Field(gt=0); included_units: Decimal = Field(default=0, ge=0); excess_unit_rate: Decimal = Field(default=0, ge=0); late_fee_per_unit: Decimal = Field(default=0, ge=0); tax_rate: Decimal = Field(default=0, ge=0, le=100); deposit_amount: Decimal = Field(default=0, ge=0); min_duration_units: int = Field(default=1, ge=1); max_duration_units: int | None = Field(default=None, ge=1)

class RatePlanOut(ORMModel):
    id: int; category_id: int; branch_id: int | None; code: str; name: str; billing_unit: str; base_rate: Decimal; included_units: Decimal; excess_unit_rate: Decimal; late_fee_per_unit: Decimal; tax_rate: Decimal; deposit_amount: Decimal; min_duration_units: int; max_duration_units: int | None; is_active: bool

class CouponCreate(BaseModel):
    code: str; discount_type: str = Field(pattern="^(percentage|fixed)$"); discount_value: Decimal = Field(gt=0); max_discount: Decimal | None = Field(default=None, ge=0); minimum_amount: Decimal = Field(default=0, ge=0); valid_from: datetime | None = None; valid_to: datetime | None = None; usage_limit: int | None = Field(default=None, ge=1)

class CouponOut(ORMModel):
    id: int; code: str; discount_type: str; discount_value: Decimal; max_discount: Decimal | None; minimum_amount: Decimal; valid_from: datetime | None; valid_to: datetime | None; usage_limit: int | None; used_count: int; is_active: bool

class AvailabilityRequest(BaseModel):
    branch_id: int; category_id: int | None = None; start_at: datetime; end_at: datetime

class QuoteRequest(BaseModel):
    asset_id: int; rate_plan_id: int; start_at: datetime; end_at: datetime; coupon_code: str | None = None

class QuoteResponse(BaseModel):
    duration_units: int; base_amount: Decimal; discount_amount: Decimal; tax_amount: Decimal; deposit_amount: Decimal; total_amount: Decimal; currency: str

class BookingCreate(BaseModel):
    customer_id: int; asset_id: int; rate_plan_id: int; pickup_branch_id: int; return_branch_id: int; start_at: datetime; end_at: datetime; coupon_code: str | None = None; notes: str | None = None

class BookingOut(ORMModel):
    id: int; booking_number: str; customer_id: int; asset_id: int; rate_plan_id: int; pickup_branch_id: int; return_branch_id: int; start_at: datetime; end_at: datetime; actual_pickup_at: datetime | None; actual_return_at: datetime | None; status: BookingStatus; currency: str; base_amount: Decimal; discount_amount: Decimal; tax_amount: Decimal; deposit_amount: Decimal; late_fee: Decimal; damage_amount: Decimal; total_amount: Decimal; paid_amount: Decimal; deposit_held: Decimal; coupon_code: str | None; pickup_meter: Decimal | None; return_meter: Decimal | None; notes: str | None; cancellation_reason: str | None; created_at: datetime

class CancelBookingRequest(BaseModel):
    reason: str = Field(min_length=3)

class PickupRequest(BaseModel):
    meter_value: Decimal = Field(ge=0); fuel_or_charge_level: Decimal | None = Field(default=None, ge=0, le=100); condition_grade: str = "good"; checklist: dict[str, Any] = Field(default_factory=dict); photos: list[str] = Field(default_factory=list); notes: str | None = None

class ReturnRequest(BaseModel):
    meter_value: Decimal = Field(ge=0); fuel_or_charge_level: Decimal | None = Field(default=None, ge=0, le=100); condition_grade: str = "good"; checklist: dict[str, Any] = Field(default_factory=dict); photos: list[str] = Field(default_factory=list); notes: str | None = None

class InspectionOut(ORMModel):
    id: int; booking_id: int; asset_id: int; inspection_type: InspectionType; meter_value: Decimal | None; fuel_or_charge_level: Decimal | None; condition_grade: str; checklist: dict; photos: list; notes: str | None; inspected_by_id: int; created_at: datetime

class ChargeCreate(BaseModel):
    charge_type: str; description: str; amount: Decimal = Field(gt=0)

class ChargeOut(ORMModel):
    id: int; booking_id: int; charge_type: str; description: str; amount: Decimal; is_paid: bool; created_at: datetime

class PaymentCreate(BaseModel):
    method: PaymentMethod; amount: Decimal = Field(gt=0); payment_type: str = "rental"; provider_reference: str | None = None; metadata: dict[str, Any] = Field(default_factory=dict)

class PaymentOut(ORMModel):
    id: int; booking_id: int; idempotency_key: str; payment_type: str; method: PaymentMethod; status: PaymentStatus; amount: Decimal; currency: str; provider_reference: str | None; created_at: datetime

class RefundCreate(BaseModel):
    payment_id: int; amount: Decimal = Field(gt=0); reason: str

class RefundOut(ORMModel):
    id: int; payment_id: int; booking_id: int; amount: Decimal; reason: str; status: PaymentStatus; created_at: datetime

class MaintenanceCreate(BaseModel):
    asset_id: int; title: str; description: str | None = None; priority: str = "medium"; scheduled_for: datetime | None = None; cost: Decimal = Field(default=Decimal("0.00"), ge=0); blocks_rental: bool = True; assigned_to_id: int | None = None

class MaintenanceUpdate(BaseModel):
    status: MaintenanceStatus | None = None; assigned_to_id: int | None = None; cost: Decimal | None = Field(default=None, ge=0); description: str | None = None

class MaintenanceOut(ORMModel):
    id: int; asset_id: int; title: str; description: str | None; priority: str; status: MaintenanceStatus; scheduled_for: datetime | None; completed_at: datetime | None; cost: Decimal; blocks_rental: bool; assigned_to_id: int | None; created_at: datetime

class DamageClaimCreate(BaseModel):
    booking_id: int; description: str; estimated_amount: Decimal = Field(default=0, ge=0); evidence: list[str] = Field(default_factory=list)

class DamageClaimReview(BaseModel):
    status: DamageClaimStatus; approved_amount: Decimal = Field(default=0, ge=0)

class DamageClaimOut(ORMModel):
    id: int; booking_id: int; asset_id: int; description: str; estimated_amount: Decimal; approved_amount: Decimal; status: DamageClaimStatus; evidence: list; created_at: datetime

class DashboardOut(BaseModel):
    total_assets: int; available_assets: int; rented_assets: int; maintenance_assets: int; active_bookings: int; overdue_bookings: int; revenue: Decimal; outstanding_balance: Decimal

class AuditOut(ORMModel):
    id: int; actor_id: int | None; action: str; entity_type: str; entity_id: int | None; branch_id: int | None; details: dict; ip_address: str | None; created_at: datetime
