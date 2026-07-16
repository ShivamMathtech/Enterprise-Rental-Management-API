import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

TEST_DB = Path(__file__).parent / "rental_test.db"
if TEST_DB.exists(): TEST_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-longer-than-thirty-two-characters"
os.environ["REDIS_URL"] = ""

from fastapi.testclient import TestClient
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Branch, User, UserRole
from app.security import hash_password

Base.metadata.create_all(engine)


def seed_admin():
    db = SessionLocal()
    if not db.query(User).filter(User.email == "admin@test.example.com").first():
        db.add(User(email="admin@test.example.com", full_name="Admin", password_hash=hash_password("Password@123"), role=UserRole.SUPER_ADMIN))
        db.commit()
    db.close()

seed_admin()
client = TestClient(app)


def login(email="admin@test.example.com", password="Password@123"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(token): return {"Authorization": f"Bearer {token}"}


def test_complete_rental_lifecycle():
    admin = login(); ah = auth(admin["access_token"])
    refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": admin["refresh_token"]})
    assert refresh.status_code == 200

    branch = client.post("/api/v1/branches", headers=ah, json={"code":"TEST","name":"Test Hub","address":"1 Test Road","city":"Delhi","state":"Delhi","country":"India","postal_code":"110001","phone":"+91-1","email":"hub@test.example.com","currency":"INR"})
    assert branch.status_code == 201, branch.text
    branch_id = branch.json()["id"]

    category = client.post("/api/v1/asset-categories", headers=ah, json={"code":"CAR","name":"Cars","asset_type":"vehicle","requires_license":True,"default_deposit":"5000"})
    assert category.status_code == 201, category.text
    category_id = category.json()["id"]

    asset = client.post("/api/v1/assets", headers=ah, json={"branch_id":branch_id,"category_id":category_id,"asset_code":"CAR-T1","name":"Test Car","registration_number":"TEST-123","meter_value":"1000","meter_unit":"km","replacement_value":"500000","attributes":{"seats":5}})
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]

    plan = client.post("/api/v1/rate-plans", headers=ah, json={"category_id":category_id,"branch_id":branch_id,"code":"DAILY","name":"Daily Rate","billing_unit":"day","base_rate":"1000","included_units":"100","excess_unit_rate":"10","late_fee_per_unit":"100","tax_rate":"18","deposit_amount":"5000","min_duration_units":1,"max_duration_units":30})
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]

    reg = client.post("/api/v1/auth/register", json={"email":"customer@test.example.com","full_name":"Customer Test","password":"Password@123","role":"customer"})
    assert reg.status_code == 201, reg.text
    customer_token = login("customer@test.example.com")["access_token"]; ch = auth(customer_token)
    customer = client.post("/api/v1/customers", headers=ch, json={"first_name":"Customer","last_name":"Test","email":"customer@test.example.com","phone":"9999999999","date_of_birth":"1990-01-01","license_number":"DL-TEST","license_expiry":"2030-01-01"})
    assert customer.status_code == 201, customer.text
    customer_id = customer.json()["id"]

    start = datetime.now(timezone.utc) + timedelta(hours=1)
    end = start + timedelta(days=2)
    available = client.post("/api/v1/availability", json={"branch_id":branch_id,"category_id":category_id,"start_at":start.isoformat(),"end_at":end.isoformat()})
    assert available.status_code == 200 and len(available.json()) == 1
    quote = client.post("/api/v1/quotes", json={"asset_id":asset_id,"rate_plan_id":plan_id,"start_at":start.isoformat(),"end_at":end.isoformat()})
    assert quote.status_code == 200, quote.text

    booking = client.post("/api/v1/bookings", headers=ch, json={"customer_id":customer_id,"asset_id":asset_id,"rate_plan_id":plan_id,"pickup_branch_id":branch_id,"return_branch_id":branch_id,"start_at":start.isoformat(),"end_at":end.isoformat()})
    assert booking.status_code == 201, booking.text
    b = booking.json(); booking_id = b["id"]

    rent_pay = client.post(f"/api/v1/bookings/{booking_id}/payments", headers={**ch,"Idempotency-Key":"rent-payment-001"}, json={"method":"card","amount":b["total_amount"],"payment_type":"rental"})
    assert rent_pay.status_code == 201, rent_pay.text
    retry = client.post(f"/api/v1/bookings/{booking_id}/payments", headers={**ch,"Idempotency-Key":"rent-payment-001"}, json={"method":"card","amount":b["total_amount"],"payment_type":"rental"})
    assert retry.status_code == 201 and retry.json()["id"] == rent_pay.json()["id"]
    deposit = client.post(f"/api/v1/bookings/{booking_id}/payments", headers={**ch,"Idempotency-Key":"deposit-payment-001"}, json={"method":"card","amount":b["deposit_amount"],"payment_type":"deposit"})
    assert deposit.status_code == 201, deposit.text
    confirmed = client.post(f"/api/v1/bookings/{booking_id}/confirm", headers=ch)
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "confirmed"

    pickup = client.post(f"/api/v1/bookings/{booking_id}/pickup", headers=ah, json={"meter_value":"1000","fuel_or_charge_level":"90","condition_grade":"good","checklist":{"tyres":True},"photos":[]})
    assert pickup.status_code == 200 and pickup.json()["status"] == "active", pickup.text
    returned = client.post(f"/api/v1/bookings/{booking_id}/return", headers=ah, json={"meter_value":"1050","fuel_or_charge_level":"70","condition_grade":"good","checklist":{"tyres":True},"photos":[]})
    assert returned.status_code == 200 and returned.json()["status"] == "completed", returned.text

    settlement = client.post(f"/api/v1/bookings/{booking_id}/settle-deposit", headers=ah)
    assert settlement.status_code == 200, settlement.text
    dash = client.get("/api/v1/admin/dashboard", headers=ah)
    assert dash.status_code == 200 and dash.json()["total_assets"] == 1


def test_maintenance_blocks_and_releases_asset():
    admin = login(); ah = auth(admin["access_token"])
    assets = client.get("/api/v1/assets").json(); asset_id = assets[0]["id"]
    work = client.post("/api/v1/maintenance", headers=ah, json={"asset_id":asset_id,"title":"Scheduled service","priority":"medium","blocks_rental":True})
    assert work.status_code == 201, work.text
    assert client.get(f"/api/v1/assets/{asset_id}").json()["status"] == "maintenance"
    complete = client.patch(f"/api/v1/maintenance/{work.json()['id']}", headers=ah, json={"status":"completed","cost":"1000"})
    assert complete.status_code == 200
    assert client.get(f"/api/v1/assets/{asset_id}").json()["status"] == "available"
