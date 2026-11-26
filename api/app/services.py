"""Use cases: each function receives a session and applies a business rule."""
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Dataset, Ingestion, Measurement


class NotFound(Exception):
    """The requested resource does not exist (404)."""


class Conflict(Exception):
    """The request breaks a business rule (409)."""


def _count_measurements(session: Session, dataset_id: uuid.UUID) -> int:
    return session.scalar(
        select(func.count()).select_from(Measurement).where(Measurement.dataset_id == dataset_id)
    )


def _dataset_read(session: Session, dataset: Dataset) -> dict:
    return {
        "id": dataset.id,
        "name": dataset.name,
        "description": dataset.description,
        "owner": dataset.owner,
        "created_at": dataset.created_at,
        "measurement_count": _count_measurements(session, dataset.id),
    }


def create_dataset(session: Session, name: str, description: str | None, owner: str) -> dict:
    dataset = Dataset(name=name, description=description, owner=owner)
    session.add(dataset)
    try:
        session.commit()
    except IntegrityError:
        # The UNIQUE constraint on name refused the insertion: name already used.
        session.rollback()
        raise Conflict("Dataset name already exists") from None
    return _dataset_read(session, dataset)


def list_datasets(session: Session) -> list[dict]:
    counts = (
        select(Measurement.dataset_id, func.count().label("n"))
        .group_by(Measurement.dataset_id)
        .subquery()
    )
    query = (
        select(Dataset, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.dataset_id == Dataset.id)
        .order_by(Dataset.created_at.desc(), Dataset.id)
    )
    return [
        {
            "id": d.id,
            "name": d.name,
            "description": d.description,
            "owner": d.owner,
            "created_at": d.created_at,
            "measurement_count": n,
        }
        for d, n in session.execute(query)
    ]


def get_dataset(session: Session, dataset_id: uuid.UUID) -> dict:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFound("Dataset not found")
    return _dataset_read(session, dataset)


def delete_dataset(session: Session, dataset_id: uuid.UUID) -> None:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFound("Dataset not found")
    session.delete(dataset)  # ON DELETE CASCADE deletes uploads and measurements
    session.commit()


def create_ingestion(session: Session, dataset_id: uuid.UUID, filename: str, content: bytes) -> Ingestion:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")
    # The content is kept as it is; the worker will read it later.
    ingestion = Ingestion(dataset_id=dataset_id, filename=filename, content=content)
    session.add(ingestion)
    session.commit()
    return ingestion


def list_ingestions(session: Session, dataset_id: uuid.UUID, status: str | None) -> list[Ingestion]:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")
    query = select(Ingestion).where(Ingestion.dataset_id == dataset_id)
    if status is not None:
        query = query.where(Ingestion.status == status)
    query = query.order_by(Ingestion.created_at.desc(), Ingestion.id)
    return list(session.scalars(query))


def get_ingestion(session: Session, ingestion_id: uuid.UUID) -> Ingestion:
    ingestion = session.get(Ingestion, ingestion_id)
    if ingestion is None:
        raise NotFound("Ingestion not found")
    return ingestion


def retry_ingestion(session: Session, ingestion_id: uuid.UUID) -> Ingestion:
    ingestion = session.get(Ingestion, ingestion_id, with_for_update=True)
    if ingestion is None:
        raise NotFound("Ingestion not found")
    if ingestion.status != "failed":
        raise Conflict("Ingestion cannot be retried")
    ingestion.status = "pending"
    ingestion.rows_total = None
    ingestion.rows_accepted = None
    ingestion.rows_rejected = None
    ingestion.rows_duplicate = None
    ingestion.errors = []
    ingestion.error_message = None
    ingestion.started_at = None
    ingestion.finished_at = None
    session.commit()
    return ingestion


def dataset_stats(
    session: Session,
    dataset_id: uuid.UUID,
    room: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> dict:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")

    query = select(
        Measurement.room,
        func.count().label("measurements"),
        func.round(func.avg(Measurement.co2_ppm), 1).label("co2_avg"),
        func.min(Measurement.co2_ppm).label("co2_min"),
        func.max(Measurement.co2_ppm).label("co2_max"),
        func.round(func.avg(Measurement.temperature_c), 1).label("temperature_avg"),
        func.round(func.avg(Measurement.humidity_pct), 1).label("humidity_avg"),
        func.max(Measurement.measured_at).label("last_measured_at"),
    ).where(Measurement.dataset_id == dataset_id)

    if room is not None:
        query = query.where(Measurement.room == room)
    if date_from is not None:
        query = query.where(Measurement.measured_at >= date_from)
    if date_to is not None:
        query = query.where(Measurement.measured_at < date_to)

    query = query.group_by(Measurement.room).order_by(Measurement.room)
    rooms = [dict(row._mapping) for row in session.execute(query)]

    return {
        "dataset_id": dataset_id,
        "room": room,
        "from": date_from,
        "to": date_to,
        "rooms": rooms,
    }
