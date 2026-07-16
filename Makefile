install:
	pip install -r requirements.txt
migrate:
	alembic upgrade head
seed:
	python -m scripts.seed
run:
	uvicorn app.main:app --reload
worker:
	celery -A app.celery_app.celery_app worker --loglevel=INFO
test:
	pytest
openapi:
	python -m scripts.export_openapi
postman:
	python -m scripts.export_postman
