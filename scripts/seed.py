from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from app.database import SessionLocal
from app.models import Asset, AssetCategory, Branch, Coupon, Customer, RatePlan, User, UserRole
from app.security import hash_password

PASSWORD = "Password@123"


def main():
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.email == "admin@rental.example.com")):
            print("Seed data already exists")
            return
        branch = Branch(code="DEL-CENTRAL", name="Delhi Central Rental Hub", address="42 Enterprise Road", city="New Delhi", state="Delhi", country="India", postal_code="110001", phone="+91-1100000000", email="delhi@rental.example.com", timezone="Asia/Kolkata", currency="INR")
        db.add(branch); db.flush()
        users = [
            User(email="admin@rental.example.com", full_name="Super Administrator", password_hash=hash_password(PASSWORD), role=UserRole.SUPER_ADMIN),
            User(email="manager@rental.example.com", full_name="Branch Manager", password_hash=hash_password(PASSWORD), role=UserRole.BRANCH_MANAGER, branch_id=branch.id),
            User(email="agent@rental.example.com", full_name="Rental Agent", password_hash=hash_password(PASSWORD), role=UserRole.RENTAL_AGENT, branch_id=branch.id),
            User(email="fleet@rental.example.com", full_name="Fleet Manager", password_hash=hash_password(PASSWORD), role=UserRole.FLEET_MANAGER, branch_id=branch.id),
            User(email="maintenance@rental.example.com", full_name="Maintenance Technician", password_hash=hash_password(PASSWORD), role=UserRole.MAINTENANCE_TECH, branch_id=branch.id),
            User(email="accounts@rental.example.com", full_name="Accountant", password_hash=hash_password(PASSWORD), role=UserRole.ACCOUNTANT, branch_id=branch.id),
            User(email="support@rental.example.com", full_name="Support Agent", password_hash=hash_password(PASSWORD), role=UserRole.SUPPORT_AGENT, branch_id=branch.id),
            User(email="customer@rental.example.com", full_name="Demo Customer", password_hash=hash_password(PASSWORD), role=UserRole.CUSTOMER),
        ]
        db.add_all(users); db.flush()
        category = AssetCategory(code="CAR-ECON", name="Economy Cars", asset_type="vehicle", description="Fuel-efficient city cars", requires_license=True, default_deposit=Decimal("10000"))
        equipment = AssetCategory(code="TOOL-POWER", name="Power Tools", asset_type="equipment", description="Professional power tools", requires_license=False, default_deposit=Decimal("2000"))
        db.add_all([category, equipment]); db.flush()
        assets = [
            Asset(branch_id=branch.id, category_id=category.id, asset_code="CAR-001", name="Honda City", manufacturer="Honda", model="City", registration_number="DL01AB1234", year=2024, meter_value=Decimal("15000"), meter_unit="km", replacement_value=Decimal("1500000"), attributes={"fuel": "petrol", "transmission": "automatic", "seats": 5}),
            Asset(branch_id=branch.id, category_id=category.id, asset_code="CAR-002", name="Hyundai i20", manufacturer="Hyundai", model="i20", registration_number="DL01AB5678", year=2023, meter_value=Decimal("23000"), meter_unit="km", replacement_value=Decimal("1100000"), attributes={"fuel": "petrol", "transmission": "manual", "seats": 5}),
            Asset(branch_id=branch.id, category_id=equipment.id, asset_code="TOOL-001", name="Bosch Rotary Hammer", manufacturer="Bosch", model="GBH 2-26", serial_number="BOSCH-GBH-001", meter_value=Decimal("120"), meter_unit="hours", replacement_value=Decimal("25000"), attributes={"power_watts": 830}),
        ]
        db.add_all(assets)
        db.add_all([
            RatePlan(category_id=category.id, branch_id=branch.id, code="CAR-DAILY", name="Economy Daily", billing_unit="day", base_rate=Decimal("2500"), included_units=Decimal("200"), excess_unit_rate=Decimal("12"), late_fee_per_unit=Decimal("500"), tax_rate=Decimal("18"), deposit_amount=Decimal("10000"), min_duration_units=1, max_duration_units=30),
            RatePlan(category_id=equipment.id, branch_id=branch.id, code="TOOL-DAILY", name="Tool Daily", billing_unit="day", base_rate=Decimal("500"), included_units=Decimal("8"), excess_unit_rate=Decimal("75"), late_fee_per_unit=Decimal("200"), tax_rate=Decimal("18"), deposit_amount=Decimal("2000"), min_duration_units=1, max_duration_units=14),
        ])
        db.add(Coupon(code="WELCOME10", discount_type="percentage", discount_value=Decimal("10"), max_discount=Decimal("1000"), minimum_amount=Decimal("1000"), usage_limit=100))
        db.add(Customer(user_id=users[-1].id, customer_number="CUS-DEMO-001", first_name="Demo", last_name="Customer", email="customer@rental.example.com", phone="+91-9000000000", date_of_birth=date(1995, 1, 1), address="New Delhi", identity_type="passport", identity_number="P-DEMO-001", license_number="DL-DEMO-001", license_expiry=date.today() + timedelta(days=730)))
        db.commit()
        print("Seed complete")
        print("Password for all demo users:", PASSWORD)
    finally:
        db.close()

if __name__ == "__main__":
    main()
