"""Entry point of the CampusData API."""
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.database import engine
from app.routes import datasets, ingestions

app = FastAPI(title="CampusData", version="0.1.0")
app.include_router(datasets)
app.include_router(ingestions)


@app.exception_handler(OperationalError)
def database_unavailable(request: Request, error: OperationalError):
    """Database unreachable during a business request: 503 with a generic message."""
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/health/live")
def live():
    """The process answers, without depending on PostgreSQL."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """The database answers AND the three tables exist (empty tables are accepted)."""
    try:
        with engine.connect() as connection:
            for table in ("datasets", "ingestions", "measurements"):
                connection.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ready"}


@app.get("/api/version")
def version():
    version_file = Path(__file__).with_name("VERSION")
    value = version_file.read_text().strip() if version_file.exists() else "dev"
    return {"version": value}