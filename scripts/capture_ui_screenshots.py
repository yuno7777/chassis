"""Capture 1920x1080 (1080p) screenshots of the live Chassis Operations & HITL Sign-Off UI."""

from __future__ import annotations

import os
import pathlib

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "docs" / "assets"
WEB_PORT = os.environ.get("CHASSIS_WEB_PORT", "3000")
WEB_URL = f"http://localhost:{WEB_PORT}"


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page = context.new_page()

        # 1. Load Freight Logistics & trigger a live $7,450 HITL exception so approval queue is populated
        page.goto(WEB_URL, wait_until="networkidle")
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Run $7,450 Freight Exception (HITL)").click()
        page.wait_for_timeout(1500)
        page.get_by_role("button", name="Run $420 Minor Variance (Auto-Approve)").click()
        page.wait_for_timeout(1200)

        p1 = ASSETS_DIR / "dashboard_freight_hitl.png"
        page.screenshot(path=str(p1), full_page=False)
        print(f"Captured {p1} (1920x1080)")

        # 2. Open the Workflow Checkpoint Timeline drawer
        page.get_by_role("button", name="Inspect Checkpoints").first.click()
        page.wait_for_timeout(900)
        p2 = ASSETS_DIR / "dashboard_checkpoint_drawer.png"
        page.screenshot(path=str(p2), full_page=False)
        print(f"Captured {p2} (1920x1080)")

        # Close drawer
        page.get_by_role("button", name="Close").click()
        page.wait_for_timeout(400)

        # 3. Switch to Tenant B (Nimbus SaaS IT) and trigger Okta Super Admin HITL + Standard Auto-Approve
        page.get_by_role("button", name="Nimbus SaaS IT").click()
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Run Okta Super Admin Grant (HITL)").click()
        page.wait_for_timeout(1500)
        page.get_by_role("button", name="Run Standard Eng Viewer Grant (Auto-Approve)").click()
        page.wait_for_timeout(1200)

        p3 = ASSETS_DIR / "dashboard_saas_it.png"
        page.screenshot(path=str(p3), full_page=False)
        print(f"Captured {p3} (1920x1080)")

        # 4. Scroll down to capture Recent Workflows + Immutable Hash-Chained Audit Log
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(600)
        p4 = ASSETS_DIR / "dashboard_audit_log.png"
        page.screenshot(path=str(p4), full_page=False)
        print(f"Captured {p4} (1920x1080)")

        browser.close()


if __name__ == "__main__":
    main()
