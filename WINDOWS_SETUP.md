# Windows Setup

## 1. Install Python

Use Python 3.12 and confirm:

```powershell
py -3.12 --version
```

## 2. Create the environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

When PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## 3. Configure SQLite

```powershell
Copy-Item .env.example .env
```

Set:

```env
DATABASE_URL=sqlite:///./rental_management.db
REDIS_URL=
TRUSTED_HOSTS=localhost,127.0.0.1,testserver
SECRET_KEY=replace-with-a-long-random-secret
```

## 4. Migrate, seed and run

```powershell
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload
```

Swagger is available at `http://127.0.0.1:8000/docs`.

## 5. Run tests

```powershell
pytest
```

## Common problems

### Pydantic settings parsing

`CORS_ORIGINS` and `TRUSTED_HOSTS` are comma-separated strings in this project:

```env
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
TRUSTED_HOSTS=localhost,127.0.0.1,testserver
```

### PostgreSQL driver error

Reinstall the binary driver:

```powershell
pip install --force-reinstall "psycopg[binary]==3.3.2"
```

### Alembic imports the wrong project

Run commands from the folder containing `alembic.ini`.
