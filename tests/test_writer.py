import importlib.util
import random
from datetime import UTC
from pathlib import Path

from producer import EventGenerator
from profiles import MODELS, build_tenants
from scenarios import ScenarioManager

# Every service has a main.py, so load the writer's by path.
_spec = importlib.util.spec_from_file_location(
    "clickhouse_writer", Path(__file__).resolve().parents[1] / "consumers" / "clickhouse_writer" / "main.py"
)
writer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(writer)
COLUMNS, parse_event = writer.COLUMNS, writer.parse_event


def test_every_generated_event_maps_onto_the_table_columns():
    random.seed(1)
    gen = EventGenerator(
        build_tenants(5), {m: 1.0 for m in MODELS}, {"us-east-1": 1.0}, {"api": 1.0}, {"stop": 1.0}, ScenarioManager()
    )
    for _ in range(200):
        row = parse_event(gen.generate_one())
        assert len(row) == len(COLUMNS)
        assert row[COLUMNS.index("ts")].tzinfo == UTC


def test_a_zulu_timestamp_is_utc():
    event = {c: 0 for c in COLUMNS} | {"ts": "2026-01-01T12:00:00Z", "error_type": None}
    assert parse_event(event)[1].utcoffset().total_seconds() == 0
