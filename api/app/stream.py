"""Kafka stream consumer: checks each message and stores the measurement.

    python -m app.stream      runs continuously (S2 terminal 4, Compose, Kubernetes)

The stream measurements go to a dedicated dataset, created on the first message. The
stream is tracked there as a permanent upload named "kafka:<topic>", always succeeded:
its counters grow with each message, and the interface shows it like any other upload.
"""
import json
import logging
import os
import signal
import time
from datetime import datetime, timezone

from confluent_kafka import Consumer, KafkaException, TopicPartition
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.ingestion import EXPECTED_HEADER, MAX_DETAILED_ERRORS, check_line
from app.models import Dataset, Ingestion, Measurement

TOPIC = os.environ.get("KAFKA_TOPIC", "campus.measurements")
DATASET_NAME = os.environ.get("STREAM_DATASET_NAME", "Sensor stream (Kafka)")
STREAM_FILENAME = f"kafka:{TOPIC}"
RETRY_SECONDS = 5

log = logging.getLogger("stream")


def parse_message(raw: bytes | None, now: datetime) -> dict:
    """Check a message. Returns the measurement, or raises ValueError with the reason."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("Invalid message") from None
    if not isinstance(data, dict) or set(data) != set(EXPECTED_HEADER):
        raise ValueError("Invalid message")
    return check_line([str(data[key]) for key in EXPECTED_HEADER], now)


def stream_ingestion(session: Session) -> Ingestion:
    """Find, or create on the first message, the stream dataset and its permanent upload."""
    query = select(Dataset).where(Dataset.name == DATASET_NAME).with_for_update()
    dataset = session.scalars(query).first()
    if dataset is None:
        session.execute(
            insert(Dataset)
            .values(name=DATASET_NAME, owner="Sensors", description=f"Measurements received from topic {TOPIC}")
            .on_conflict_do_nothing(index_elements=["name"])
        )
        dataset = session.scalars(query).one()
    ingestion = session.scalars(
        select(Ingestion).where(Ingestion.dataset_id == dataset.id, Ingestion.filename == STREAM_FILENAME)
    ).first()
    if ingestion is None:
        now = datetime.now(timezone.utc)
        ingestion = Ingestion(
            dataset_id=dataset.id,
            filename=STREAM_FILENAME,
            content=b"",
            status="succeeded",
            rows_total=0,
            rows_accepted=0,
            rows_rejected=0,
            rows_duplicate=0,
            errors=[],
            started_at=now,
        )
        session.add(ingestion)
        session.flush()
    return ingestion


def handle(raw: bytes | None, now: datetime | None = None) -> str:
    """Process a message in ONE transaction. Returns accepted, duplicate or the rejection reason."""
    now = now or datetime.now(timezone.utc)
    with SessionLocal() as session:
        ingestion = stream_ingestion(session)
        ingestion.rows_total += 1
        try:
            row = parse_message(raw, now)
        except ValueError as error:
            outcome = str(error)
            ingestion.rows_rejected += 1
            if len(ingestion.errors) < MAX_DETAILED_ERRORS:
                ingestion.errors = [*ingestion.errors, {"line": ingestion.rows_total, "reason": outcome}]
        else:
            inserted = session.execute(
                insert(Measurement)
                .values(**row, dataset_id=ingestion.dataset_id, ingestion_id=ingestion.id)
                .on_conflict_do_nothing(index_elements=["dataset_id", "room", "measured_at"])
                .returning(Measurement.id)
            ).first()
            if inserted is None:
                outcome = "duplicate"
                ingestion.rows_duplicate += 1
            else:
                outcome = "accepted"
                ingestion.rows_accepted += 1
        ingestion.finished_at = datetime.now(timezone.utc)
        session.commit()
    return outcome


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    servers = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092")
    consumer = Consumer(
        {
            "bootstrap.servers": servers,
            "group.id": os.environ.get("KAFKA_GROUP_ID", "campus-stream"),
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
            "allow.auto.create.topics": True,
        }
    )
    consumer.subscribe([TOPIC])
    stopping: list[bool] = []
    signal.signal(signal.SIGTERM, lambda *_: stopping.append(True))
    log.info("reading topic %s on %s", TOPIC, servers)
    try:
        while not stopping:
            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                log.warning("kafka: %s", message.error())
                continue
            try:
                outcome = handle(message.value())
            except (OperationalError, ProgrammingError):
                log.error("database unavailable, message re-read in %s s", RETRY_SECONDS)
                consumer.seek(TopicPartition(message.topic(), message.partition(), message.offset()))
                time.sleep(RETRY_SECONDS)
                continue
            try:
                consumer.commit(message=message, asynchronous=False)
            except KafkaException as error:
                log.warning("offset not committed (%s)", error)
            log.info(
                "message partition %s offset %s: %s", message.partition(), message.offset(), outcome
            )
    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())