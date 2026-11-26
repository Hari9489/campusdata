"""Read a CSV file and check each line. No access to the database or to HTTP."""
import csv
import io
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

EXPECTED_HEADER = ["room", "measured_at", "co2_ppm", "temperature_c", "humidity_pct"]
MAX_ROWS = 10_000
MAX_DETAILED_ERRORS = 20


class FileRejected(Exception):
    """The whole file is refused: the upload will become failed, without any measurement."""


@dataclass
class ParseResult:
    rows: list[dict] = field(default_factory=list)  # valid lines, ready to insert
    rows_total: int = 0  # data lines read (header and empty lines excluded)
    rows_rejected: int = 0
    errors: list[dict] = field(default_factory=list)  # first 20 errors only


def check_line(values: list[str], now: datetime) -> dict:
    """Check one line. Returns the measurement, or raises ValueError with the reason."""
    # Rule 1: exactly 5 columns.
    if len(values) != 5:
        raise ValueError("Expected 5 columns")
    room, measured_at, co2, temperature, humidity = values

    # Rule 2: room of 1 to 30 characters, after removing spaces.
    room = room.strip()
    if not 1 <= len(room) <= 30:
        raise ValueError("Invalid room")

    # Rule 3: ISO 8601 date with time zone.
    try:
        when = datetime.fromisoformat(measured_at.strip())
    except ValueError:
        raise ValueError("Invalid measured_at") from None
    if when.tzinfo is None:
        raise ValueError("Invalid measured_at")

    # Rule 4: no more than 5 minutes in the future.
    if when > now + timedelta(minutes=5):
        raise ValueError("measured_at in the future")

    # Rule 5: integer CO2 between 250 and 10,000.
    try:
        co2_ppm = int(co2)
    except ValueError:
        raise ValueError("Invalid co2_ppm") from None
    if not 250 <= co2_ppm <= 10_000:
        raise ValueError("Invalid co2_ppm")

    # Rule 6: temperature between -30 and 60.
    try:
        temperature_c = float(temperature)
    except ValueError:
        raise ValueError("Invalid temperature_c") from None
    if not -30 <= temperature_c <= 60:
        raise ValueError("Invalid temperature_c")

    # Rule 7: humidity between 0 and 100.
    try:
        humidity_pct = float(humidity)
    except ValueError:
        raise ValueError("Invalid humidity_pct") from None
    if not 0 <= humidity_pct <= 100:
        raise ValueError("Invalid humidity_pct")

    return {
        "room": room,
        "measured_at": when.astimezone(timezone.utc),
        "co2_ppm": co2_ppm,
        "temperature_c": temperature_c,
        "humidity_pct": humidity_pct,
    }


def parse_csv(content: bytes, now: datetime) -> ParseResult:
    """Turn the raw content into valid lines and an error report."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise FileRejected("File is not valid UTF-8") from None

    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if header != EXPECTED_HEADER:
        raise FileRejected("Invalid header")

    result = ParseResult()
    # start=2: the header is line 1, the first data line is line 2.
    for line_number, values in enumerate(reader, start=2):
        if not values or all(not v.strip() for v in values):
            continue  # empty line: skipped, not counted
        result.rows_total += 1
        try:
            result.rows.append(check_line(values, now))
        except ValueError as error:
            result.rows_rejected += 1
            if len(result.errors) < MAX_DETAILED_ERRORS:
                result.errors.append({"line": line_number, "reason": str(error)})

    if result.rows_total == 0:
        raise FileRejected("No data rows")
    if result.rows_total > MAX_ROWS:
        raise FileRejected("Too many rows")
    return result
