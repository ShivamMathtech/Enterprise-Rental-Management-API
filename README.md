# Enterprise Rental Management API

A production-oriented FastAPI backend for rental businesses that manage **cars, bikes, tools, machinery, electronics, and other individually tracked assets**.

The service covers the complete rental lifecycle: branch setup, asset inventory, customer KYC, availability, quotations, booking, payment, security deposit, pickup inspection, active rental, return inspection, late/excess charges, damage claims, maintenance, refunds, settlement, reporting, and auditing.

![image](image.png)

## Highlights

- FastAPI, SQLAlchemy 2, Pydantic 2 and Alembic
- PostgreSQL for production and SQLite for local development
- JWT access tokens and rotating refresh tokens with reuse detection
- Argon2 password hashing and account lockout
- Eight-role RBAC with branch-scoped authorization
- Generic asset categories for vehicles, equipment, tools and electronics
- Conflict-safe availability and booking overlap checks
- Hourly, daily and weekly pricing
- Taxes, coupons, deposits, included usage and excess-usage rates
- Payment idempotency through the `Idempotency-Key` header
- Pickup and return inspections with meter, condition, checklist and photo metadata
- Late-return charges, damage claims and deposit settlement
- Maintenance work orders that automatically block rental inventory
- Management dashboards, utilization, overdue and maintenance-cost reports
- Audit logs and request IDs
- Redis/Celery background-task support
- Docker Compose, GitHub Actions, OpenAPI and Postman assets

## Roles

| Role               | Typical access                                                  |
| ------------------ | --------------------------------------------------------------- |
| `super_admin`      | All branches, staff, configuration, analytics and audits        |
| `branch_manager`   | Branch operations, staff, bookings, payments and reporting      |
| `rental_agent`     | Customers, reservations, pickup, return and operational charges |
| `fleet_manager`    | Assets, rate plans, inspections, maintenance and damage claims  |
| `maintenance_tech` | Assigned maintenance and asset service updates                  |
| `accountant`       | Payments, refunds, deposits and financial reporting             |
| `support_agent`    | Customer and booking support, claim visibility                  |
| `customer`         | Own profile, bookings, payments and rental history              |

## Quick start — Windows / SQLite

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`:

```env
DATABASE_URL=sqlite:///./rental_management.db
REDIS_URL=
TRUSTED_HOSTS=localhost,127.0.0.1,testserver
SECRET_KEY=replace-with-a-random-secret-longer-than-32-characters
```

Run:

```powershell
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload
```

- Swagger: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Health: `http://127.0.0.1:8000/api/v1/health`

## Docker

```bash
cp .env.example .env
docker compose up --build
```

Seed the database:

```bash
docker compose exec api python -m scripts.seed
```

## Demo accounts

All accounts use `Password@123`.

| Role                   | Email                            |
| ---------------------- | -------------------------------- |
| Super administrator    | `admin@rental.example.com`       |
| Branch manager         | `manager@rental.example.com`     |
| Rental agent           | `agent@rental.example.com`       |
| Fleet manager          | `fleet@rental.example.com`       |
| Maintenance technician | `maintenance@rental.example.com` |
| Accountant             | `accounts@rental.example.com`    |
| Support agent          | `support@rental.example.com`     |
| Customer               | `customer@rental.example.com`    |

## Main API groups

- `/api/v1/auth` — identity, sessions and staff accounts
- `/api/v1/branches` — rental locations
- `/api/v1/asset-categories` — vehicle/equipment classifications
- `/api/v1/assets` — individually tracked rental inventory
- `/api/v1/rate-plans` — hourly, daily or weekly commercial rates
- `/api/v1/coupons` — promotional pricing
- `/api/v1/availability` and `/api/v1/quotes` — discovery and pricing
- `/api/v1/customers` — KYC, license and risk data
- `/api/v1/bookings` — reservations and lifecycle transitions
- `/api/v1/maintenance` — work orders and fleet blocking
- `/api/v1/damage-claims` — damage assessment and approved charges
- `/api/v1/refunds` — payment reversal
- `/api/v1/admin` — dashboard, utilization, overdue rentals and audit logs

## Booking state flow

```text
pending_payment -> confirmed -> active -> completed
       |               |
       +-> cancelled   +-> no_show
```

A booking can be confirmed only when:

1. The rental amount is paid in full.
2. The required security deposit is held.
3. The asset is still conflict-free for the requested time.

## Payment idempotency

Every payment request requires a stable header:

```http
Idempotency-Key: checkout-7f79be40-001
```

Repeating the same request with the same key returns the original payment instead of charging twice.

## Production notes

Before processing real customers or payments:

- Replace the default JWT secret.
- Use PostgreSQL and managed Redis.
- Integrate a PCI-compliant payment provider; never store card data.
- Encrypt sensitive identity and license fields at rest.
- Store inspection photos in private object storage with signed URLs.
- Add organization-specific cancellation, insurance and compliance rules.
- Place the API behind TLS, a reverse proxy and a WAF.
- Configure backups, observability, alerting and disaster recovery.

See `SECURITY.md` and `WINDOWS_SETUP.md` for additional guidance.
