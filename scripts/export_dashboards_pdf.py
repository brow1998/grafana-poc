#!/usr/bin/env python3
"""Capture Grafana dashboards as screenshots and merge into one PDF.

Requires: stack running (Grafana on :3000 with data), then:
  pip install -r scripts/requirements-export.txt
  playwright install chromium
  python scripts/export_dashboards_pdf.py

Output: docs/llm-dashboards-preview.pdf (and PNGs in docs/dashboard-screenshots/)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "dashboard-screenshots"
PDF_PATH = ROOT / "docs" / "llm-dashboards-preview.pdf"

DASHBOARDS = [
    ("llm-exec", "01 — Executive Overview"),
    ("llm-cost", "02 — Cost & FinOps"),
    ("llm-perf", "03 — Performance & SLO"),
    ("llm-reliability", "04 — Reliability"),
    ("llm-capacity", "05 — Capacity & Ops"),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Grafana dashboards to PDF")
    parser.add_argument("--base-url", default="http://localhost:3000")
    parser.add_argument("--user", default="admin")
    parser.add_argument("--password", default="admin")
    parser.add_argument("--wait-seconds", type=int, default=25, help="Wait for panels to load")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--pdf-only", action="store_true", help="Rebuild PDF from existing PNGs")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    png_paths: list[Path] = []

    if not args.pdf_only:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("Install deps: pip install -r scripts/requirements-export.txt", file=sys.stderr)
            print("Then: playwright install chromium", file=sys.stderr)
            return 1

        time_params = "from=now-30m&to=now&timezone=browser"
        login_url = f"{args.base_url.rstrip('/')}/login"

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": args.width, "height": 1080},
                device_scale_factor=1,
            )
            page = context.new_page()

            print(f"Logging in at {login_url} ...")
            page.goto(login_url, wait_until="domcontentloaded", timeout=60_000)
            page.fill('input[name="user"]', args.user)
            page.fill('input[name="password"]', args.password)
            page.click('button[type="submit"]')
            try:
                page.wait_for_url(lambda u: "/login" not in u, timeout=30_000)
            except Exception:
                page.wait_for_timeout(2000)

            for uid, title in DASHBOARDS:
                url = f"{args.base_url.rstrip('/')}/d/{uid}?{time_params}&kiosk"
                safe = uid.replace("-", "_")
                png_path = OUT_DIR / f"{safe}.png"
                print(f"Capturing {title} ...")
                page.goto(url, wait_until="domcontentloaded", timeout=120_000)
                page.wait_for_timeout(args.wait_seconds * 1000)
                page.screenshot(path=str(png_path), full_page=True)
                png_paths.append(png_path)
                print(f"  -> {png_path}")

            browser.close()
    else:
        for uid, _ in DASHBOARDS:
            p = OUT_DIR / f"{uid.replace('-', '_')}.png"
            if not p.exists():
                print(f"Missing {p}", file=sys.stderr)
                return 1
            png_paths.append(p)

    try:
        from PIL import Image
    except ImportError:
        print("pip install Pillow", file=sys.stderr)
        return 1

    images: list[Image.Image] = []
    for path in png_paths:
        im = Image.open(path).convert("RGB")
        images.append(im)

    PDF_PATH.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        PDF_PATH,
        save_all=True,
        append_images=images[1:],
        resolution=100.0,
        quality=85,
    )
    print(f"\nPDF written: {PDF_PATH} ({len(images)} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
