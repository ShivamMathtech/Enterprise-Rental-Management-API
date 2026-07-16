from celery import Celery
from app.config import get_settings

settings = get_settings()
broker = settings.redis_url or "redis://redis:6379/0"
celery_app = Celery("rental_tasks", broker=broker, backend=broker)
celery_app.conf.update(task_serializer="json", result_serializer="json", accept_content=["json"], timezone="UTC", enable_utc=True)
