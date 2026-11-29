"""Capture host hardware and toolchain versions into docs/_measured/env_specs.json."""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys


def _run_version(cmd: list[str]) -> str | None:
    try:
        exe = shutil.which(cmd[0]) or cmd[0]
        proc = subprocess.run(
            [exe, *cmd[1:]],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode == 0 and out:
            return out.splitlines()[0].strip()
    except Exception:
        return None
    return None


def _get_cpu_model() -> str:
    if platform.system() == "Windows":
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name).Trim()",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            pass
    elif platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as fh:
                for line in fh:
                    if "model name" in line:
                        return line.split(":", 1)[1].strip()
        except Exception:
            pass
    elif platform.system() == "Darwin":
        out = _run_version(["sysctl", "-n", "machdep.cpu.brand_string"])
        if out:
            return out
    return platform.processor() or platform.machine() or "unknown"


def _get_ram_gb() -> float:
    if platform.system() == "Windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullTotalPhys / (1024**3), 2)
    elif platform.system() == "Linux":
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        return round(kb / (1024**2), 2)
        except Exception:
            pass
    elif platform.system() == "Darwin":
        out = _run_version(["sysctl", "-n", "hw.memsize"])
        if out and out.isdigit():
            return round(int(out) / (1024**3), 2)
    return 0.0


def main() -> None:
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    out_path = repo_root / "docs" / "_measured" / "env_specs.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    terraform_ver = (
        _run_version(["terraform", "--version"])
        if shutil.which("terraform")
        else "docker:hashicorp/terraform:1.9"
    )

    specs = {
        "timestamp_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "os_platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "cpu_model": _get_cpu_model(),
        "cpu_logical_cores": os.cpu_count() or 1,
        "ram_total_gb": _get_ram_gb(),
        "python": platform.python_version(),
        "uv": _run_version(["uv", "--version"]) or "unknown",
        "node": _run_version(["node", "--version"]) or "unknown",
        "npm": _run_version(["npm", "--version"]) or "unknown",
        "docker": _run_version(["docker", "--version"]) or "unknown",
        "docker_compose": _run_version(["docker", "compose", "version"]) or "unknown",
        "terraform": terraform_ver or "docker:hashicorp/terraform:1.9",
        "pdf_renderer": "playwright-chromium",
    }

    out_path.write_text(json.dumps(specs, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    print(json.dumps(specs, indent=2))


if __name__ == "__main__":
    sys.exit(main())
