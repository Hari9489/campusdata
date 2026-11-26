"""PostgreSQL connection: one engine for the whole application, one session per request."""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# The database address comes from the environment: never a password in the code.
engine = create_engine(
    os.environ["DATABASE_URL"],
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    """Parent class of every table."""


def get_session():
    """Open a session for one request, then close it whatever happens."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
