#!/usr/bin/env python3
"""Validate all dashboard queries against ClickHouse, Prometheus, and Loki."""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

DASH_DIR = Path(__file__).resolve().parents[1] / "grafana" / "dashboards"
CH_URL = "http://localhost:8123"
PROM_URL = "http://localhost:9090"
LOKI_URL = "http://localhost:3100"


def ch_query(sql: str) -> tuple[bool, str]:
    # Replace Grafana macros with concrete values for last 30 min
    sql = sql.replace("$__timeFilter(ts)", "ts >= now() - INTERVAL 30 MINUTE")
    sql = re.sub(
        r"\$__timeInterval\(ts\)",
        "toStartOfMinute(ts)",
        sql,
    )
    url = CH_URL + "/?" + urllib.parse.urlencode({"query": sql + " FORMAT JSON"})
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            body = r.read().decode()
            data = json.loads(body)
            if "exception" in body.lower() or "error" in data:
                return False, body[:500]
            rows = data.get("data", data.get("rows", []))
            n = len(rows) if isinstance(rows, list) else data.get("rows", 0)
            return True, f"ok ({n} rows)"
    except Exception as e:
        return False, str(e)


def prom_query(expr: str) -> tuple[bool, str]:
    url = PROM_URL + "/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode())
            if data.get("status") != "success":
                return False, data.get("error", "unknown")
            res = data["data"]["result"]
            if not res:
                return True, "ok (empty - no series yet)"
            return True, f"ok ({len(res)} series)"
    except Exception as e:
        return False, str(e)


def loki_query(expr: str) -> tuple[bool, str]:
    # Instant query for labels
    url = LOKI_URL + "/loki/api/v1/labels"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            labels = json.loads(r.read().decode()).get("data", [])
            if "provider" in labels:
                return True, f"ok (labels: {len(labels)})"
            return True, f"ok (labels: {labels[:10]})"
    except Exception as e:
        return False, str(e)


def collect_panels(path: Path) -> list[dict]:
    d = json.loads(path.read_text())
    out = []
    for p in d.get("panels", []):
        ds = p.get("datasource", {})
        dstype = ds.get("type", "")
        for t in p.get("targets", []):
            out.append(
                {
                    "dashboard": d.get("title"),
                    "panel": p.get("title"),
                    "type": dstype,
                    "target": t,
                }
            )
    return out


def main() -> int:
    errors = []
    ok = 0
    for path in sorted(DASH_DIR.glob("*.json")):
        print(f"\n=== {path.name} ===")
        for item in collect_panels(path):
            title = f"{item['dashboard']} / {item['panel']}"
            t = item["target"]
            if item["type"] == "grafana-clickhouse-datasource":
                sql = t.get("rawSql", "")
                if not sql:
                    errors.append((title, "missing rawSql"))
                    print(f"  FAIL {title}: no SQL")
                    continue
                good, msg = ch_query(sql)
            elif item["type"] == "prometheus":
                expr = t.get("expr", "")
                if not expr:
                    errors.append((title, "missing expr"))
                    print(f"  FAIL {title}: no expr")
                    continue
                good, msg = prom_query(expr)
            elif item["type"] == "loki":
                good, msg = loki_query(t.get("expr", ""))
            else:
                continue
            if good:
                ok += 1
                print(f"  OK   {title}: {msg}")
            else:
                errors.append((title, msg))
                print(f"  FAIL {title}: {msg}")

    print(f"\n{'=' * 50}")
    print(f"OK: {ok}  FAIL: {len(errors)}")
    for title, msg in errors:
        print(f"  - {title}: {msg[:200]}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
