"""Ingestion worker: takes pending uploads and processes them, outside the API process.

    python -m app.worker          runs in a loop (Compose)
    python -m app.worker --once   processes everything waiting, then stops (S2, CronJob)
"""
import argparse
import logging
import os
import time
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.database import SessionLocal
from app.ingestion import FileRejected, parse_csv
from app.models import Ingestion, Measurement

log = logging.getLogger("worker")


def claim_next() -> Ingestion | None:
    """Transaction 1: reserve the oldest pending upload and set it to running."""
    with SessionLocal() as session:
        ingestion = session.scalars(
            select(Ingestion)
            .where(Ingestion.status == "pending")
            .order_by(Ingestion.created_at, Ingestion.id)
            .limit(1)
            # SKIP LOCKED: if another worker has already locked this upload, move on to the next one.
            .with_for_update(skip_locked=True)
        ).first()
        if ingestion is None:
            return None
        ingestion.status = "running"
        ingestion.started_at = datetime.now(timezone.utc)
        session.commit()  # running is visible to the API right away
        return ingestion


def process(ingestion: Ingestion, now: datetime | None = None) -> None:
    """Transaction 2: check the lines, insert the measurements and conclude the upload."""
    now = now or datetime.now(timezone.utc)
    with SessionLocal() as session:
        current = session.get(Ingestion, ingestion.id)
        try:
            result = parse_csv(current.content, now)
            accepted = 0
            if result.rows:
                rows = [
                    {**row, "dataset_id": current.dataset_id, "ingestion_id": current.id}
                    for row in result.rows
                ]
                # ON CONFLICT DO NOTHING: a measurement already present is skipped, not duplicated.
                statement = (
                    insert(Measurement)
                    .values(rows)
                    .on_conflict_do_nothing(index_elements=["dataset_id", "room", "measured_at"])
                    .returning(Measurement.id)  # one row returned per measurement actually inserted
                )
                accepted = len(session.execute(statement).all())
            current.rows_total = result.rows_total
            current.rows_accepted = accepted
            current.rows_rejected = result.rows_rejected
            current.rows_duplicate = len(result.rows) - accepted
            current.errors = result.errors
            current.status = "succeeded"
            current.finished_at = datetime.now(timezone.utc)
            session.commit()  # measurements and status committed together, or not at all
            log.info("upload %s: succeeded (%s accepted)", current.id, accepted)
        except Exception as error:
            # Nothing is inserted: cancel everything, then record the failure in another transaction.
            session.rollback()
            message = str(error) if isinstance(error, FileRejected) else "Processing error"
            failed = session.get(Ingestion, ingestion.id)
            failed.status = "failed"
            failed.error_message = message
            failed.finished_at = datetime.now(timezone.utc)
            session.commit()
            log.warning("upload %s: failed (%s)", ingestion.id, message)


def run_once(now: datetime | None = None) -> int:
    """Process every pending upload. Returns the number of uploads processed."""
    count = 0
    while (ingestion := claim_next()) is not None:
        process(ingestion, now)
        count += 1
    return count


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="CampusData ingestion worker")
    parser.add_argument("--once", action="store_true", help="process then stop")
    args = parser.parse_args()
    interval = float(os.environ.get("WORKER_INTERVAL_SECONDS", "5"))

    if args.once:
        # Database unreachable: exit with an error, Kubernetes will retry the Job.
        log.info("%s upload(s) processed", run_once())
        return 0
    while True:
        try:
            run_once()
        except OperationalError:
            log.error("database unavailable, retrying in %s s", interval)
        except ProgrammingError:
            # Missing tables: init_db has not been run yet. Wait instead of crashing.
            log.error("missing tables (run python -m app.init_db), retrying in %s s", interval)
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())