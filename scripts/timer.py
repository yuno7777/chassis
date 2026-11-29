"""Cross-platform onboarding timer & YAML/diff recorder for Tenant B repeatability proof."""

from __future__ import annotations

import datetime
import json
import pathlib
import subprocess
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MEASURED_DIR = REPO_ROOT / "docs" / "_measured"


def _git_diff_files(tag: str, path: str) -> list[str]:
    proc = subprocess.run(
        ["git", "diff", "--name-only", tag, "HEAD", "--", path],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    committed = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    proc_wt = subprocess.run(
        ["git", "diff", "--name-only", "--", path],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    working = [line.strip() for line in proc_wt.stdout.splitlines() if line.strip()]
    return sorted(set(committed + working))


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python scripts/timer.py <start|stop> <label>", file=sys.stderr)
        return 2

    action = sys.argv[1].lower()
    label = sys.argv[2]
    MEASURED_DIR.mkdir(parents=True, exist_ok=True)
    state_file = MEASURED_DIR / f".{label}_timer.json"

    if action == "start":
        payload = {
            "label": label,
            "started_utc": datetime.datetime.now(datetime.UTC).isoformat(),
            "started_epoch": time.time(),
        }
        state_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Timer started for {label}: {payload['started_utc']}")
        return 0

    if action == "stop":
        if not state_file.exists():
            print(f"Timer state file not found for {label}", file=sys.stderr)
            return 1
        start_data = json.loads(state_file.read_text(encoding="utf-8"))
        now_epoch = time.time()
        elapsed_seconds = round(max(0.1, now_epoch - float(start_data["started_epoch"])), 2)
        elapsed_minutes = round(elapsed_seconds / 60.0, 2)

        tenant_dir = REPO_ROOT / "tenants" / "saas_it_onboarding"
        yaml_files: dict[str, int] = {}
        for yf in sorted(tenant_dir.glob("*.yaml")):
            lines = yf.read_text(encoding="utf-8").splitlines()
            yaml_files[str(yf.relative_to(REPO_ROOT)).replace("\\", "/")] = len(lines)

        core_changed = _git_diff_files("tenant-a-complete", "core/")
        gateway_changed = _git_diff_files("tenant-a-complete", "gateway/")

        result = {
            "tenant_id": "saas_it_onboarding",
            "baseline_tag": "tenant-a-complete",
            "started_utc": start_data["started_utc"],
            "finished_utc": datetime.datetime.now(datetime.UTC).isoformat(),
            "elapsed_seconds": elapsed_seconds,
            "elapsed_minutes": elapsed_minutes,
            "yaml_files": yaml_files,
            "total_yaml_lines": sum(yaml_files.values()),
            "core_files_changed": len(core_changed),
            "gateway_files_changed": len(gateway_changed),
            "core_changed_list": core_changed,
            "gateway_changed_list": gateway_changed,
        }
        out_path = MEASURED_DIR / f"{label}_onboarding.json"
        out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        state_file.unlink(missing_ok=True)
        print(f"Wrote {out_path}")
        print(json.dumps(result, indent=2))
        return 0

    print(f"Unknown action: {action}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
