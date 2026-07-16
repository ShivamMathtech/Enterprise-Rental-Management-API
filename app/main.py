from contextlib import asynccontextmanager
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from app.config import get_settings
from app.routes import admin, auth, bookings, customers, finance, health, inventory, operations

settings = get_settings()

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=("Production-oriented rental management backend for vehicles, bikes, tools and equipment. "
                 "Includes branch operations, availability, pricing, bookings, inspections, deposits, payments, maintenance, damage claims and analytics."),
    lifespan=lifespan,
    contact={"name": "MathTech", "email": "engineering@mathtech.example.com"},
    license_info={"name": "MIT"},
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)

@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid4()))
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": {"code": "VALIDATION_ERROR", "message": "Request validation failed", "details": exc.errors(), "request_id": request.headers.get("X-Request-ID")}})

@app.get("/", tags=["System"])
def root():
    return {"service": settings.app_name, "version": settings.app_version, "docs": "/docs", "health": f"{settings.api_v1_prefix}/health"}

for router in [health.router, auth.router, inventory.router, customers.router, bookings.router, operations.router, finance.router, admin.router]:
    app.include_router(router, prefix=settings.api_v1_prefix)
