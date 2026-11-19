import json
from pathlib import Path

import generate_dashboards

DASHBOARDS = Path(__file__).resolve().parents[1] / "grafana" / "dashboards"


def test_committed_dashboards_match_the_generator():
    # Dashboards are generated; hand edits to the JSON would be lost on the next regeneration.
    for name, dashboard in generate_dashboards.FILES:
        committed = json.loads((DASHBOARDS / name).read_text())
        assert committed == json.loads(json.dumps(dashboard)), f"{name} drifted: run scripts/generate_dashboards.py"


def test_panel_ids_are_unique_per_dashboard():
    for name, dashboard in generate_dashboards.FILES:
        ids = [p["id"] for p in dashboard["panels"]]
        assert len(ids) == len(set(ids)), name


def test_every_query_panel_has_a_query():
    for _, dashboard in generate_dashboards.FILES:
        for panel in dashboard["panels"]:
            for target in panel.get("targets", []):
                assert target.get("rawSql") or target.get("expr"), panel["title"]
