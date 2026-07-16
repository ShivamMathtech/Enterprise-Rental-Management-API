from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.orm import Session
from fastapi import Depends
from app.database import get_db

router = APIRouter(tags=["System"])

@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "service": "enterprise-rental-management-api"}

@router.get("/ready")
def ready():
    return {"status": "ready"}
