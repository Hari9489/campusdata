"""Simulated sensor stream producer for Kafka topic campus.measurements."""
import argparse
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

ROOMS = ("A101", "A102", "B201")
TOPIC = os.environ.get("KAFKA_TOPIC", "campus.measurements")
log = logging.getLogger("simulator")


def messages(start: datetime, step_seconds: int = 10):
    """Yield (number, key, payload_bytes, kind) tuples.

    Every 5th message in each block of 10 is invalid; every 10th duplicates the 9th.
    """
    prev_valid_bytes: bytes | None = None
    prev_room: str = ROOMS[0]
    for index in range(1, 10_000_000):
        room = ROOMS[(index - 1) % len(ROOMS)]
        ts = (start + timedelta(seconds=(index - 1) * step_seconds)).isoformat()
        block = (index - 1) // 10
        pos_in_ten = ((index - 1) % 10) + 1

        if pos_in_ten == 10 and prev_valid_bytes is not None:
            yield index, prev_room, prev_valid_bytes, "duplicate"
            continue

        if pos_in_ten == 5:
            anomaly = block % 3
            if anomaly == 0:
                payload = {
                    "room": room,
                    "measured_at": ts,
                    "co2_ppm": 99999,
                    "temperature_c": 21.0,
                    "humidity_pct": 45.0,
                }
                yield index, room, json.dumps(payload).encode("utf-8"), "Invalid co2_ppm"
            elif anomaly == 1:
                yield index, room, b"not-json-payload", "Invalid message"
            else:
                payload = {
                    "room": room,
                    "measured_at": ts,
                    "co2_ppm": 650,
                    "temperature_c": 21.0,
                    "humidity_pct": 140.0,
                }
                yield index, room, json.dumps(payload).encode("utf-8"), "Invalid humidity_pct"
            continue

        payload = {
            "room": room,
            "measured_at": ts,
            "co2_ppm": 430 + ((index * 37) % 663),
            "temperature_c": round(19.5 + ((index * 3) % 30) * 0.1, 1),
            "humidity_pct": round(40.0 + ((index * 7) % 150) * 0.1, 1),
        }
        raw = json.dumps(payload).encode("utf-8")
        prev_valid_bytes = raw
        prev_room = room
        yield index, room, raw, "valid"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="CampusData sensor simulator")
    parser.add_argument("--count", type=int, default=30, help="number of messages to send")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between rounds")
    args = parser.parse_args()

    servers = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092")
    producer = Producer({"bootstrap.servers": servers})
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    log.info("sending to %s, topic %s, one round every %s s", servers, TOPIC, args.interval)

    for number, key, value, kind in messages(start, 10):
        if number > args.count:
            break
        producer.produce(TOPIC, key=key.encode("utf-8"), value=value)
        producer.poll(0)
        log.info("message %s -> %s: %s", number, key, kind)
        if number % len(ROOMS) == 0 and args.interval > 0:
            time.sleep(args.interval)

    producer.flush()
    log.info("all messages confirmed by Kafka")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())