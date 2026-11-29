"""Cross-platform Terraform wrapper with automatic Docker fallback."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("Usage: python scripts/run_terraform.py <terraform args...>", file=sys.stderr)
        return 2

    repo_root = pathlib.Path(__file__).resolve().parent.parent
    tf_dir = repo_root / "infra" / "terraform"

    if shutil.which("terraform"):
        cmd = ["terraform", f"-chdir={tf_dir}", *args]
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{tf_dir}:/workspace",
            "-w",
            "/workspace",
            "hashicorp/terraform:1.9",
            *args,
        ]

    proc = subprocess.run(cmd, check=False)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
