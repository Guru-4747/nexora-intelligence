"""Each source has fetch(cities) -> list[Record]. To add one, write its module
and register it in collector.SOURCES."""
import logging

from pydantic import ValidationError

from nexora.schema import Record

log = logging.getLogger("nexora")


def add(records: list, **fields) -> None:
    """Append a valid record. Missing values are skipped, bad ones are logged."""
    if fields.get("value") is None:
        return
    try:
        records.append(Record(**fields))
    except ValidationError as e:
        log.warning("Rejected %s %s: %s", fields.get("source"), fields.get("location_id"),
                    e.errors()[0]["msg"])
