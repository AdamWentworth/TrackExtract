"""Audit the resolved engine extras without downloading the ML wheels."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "engine"
CPU_LOCK = ENGINE / "windows-cpu.lock"
# Known findings for the optional hardware-specific PyTorch builds. Fail on new IDs.
CUDA_ADVISORIES = set(
    """
PYSEC-2025-193 PYSEC-2025-194 PYSEC-2025-195 PYSEC-2025-203 PYSEC-2025-204 PYSEC-2025-206
PYSEC-2026-139 PYSEC-2026-1856 PYSEC-2026-1970 PYSEC-2026-2286
""".split()
)
KNOWN_ADVISORIES = {
    ("runtime-gpu", "torch", "2.7.1"): CUDA_ADVISORIES,
    ("runtime-dml", "torch", "2.4.1"): CUDA_ADVISORIES
    | set(
        """
    PYSEC-2024-259 PYSEC-2025-41 PYSEC-2025-189 PYSEC-2025-190 PYSEC-2025-191 PYSEC-2025-192
    PYSEC-2025-198 PYSEC-2025-205 PYSEC-2025-207 PYSEC-2025-208 PYSEC-2025-209
    """.split()
    ),
}


def audit(extra: str, output: Path) -> bool:
    options = [] if extra == "dev" else ["--python-platform", "windows"]
    if extra == "runtime-cpu":
        options.extend(["-c", str(CPU_LOCK)])
    if extra == "runtime-gpu":
        options.extend(["-c", str(ENGINE / "constraints-runtime-gpu.txt")])
    print(f"Auditing {extra}", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "uv",
            "pip",
            "compile",
            str(ENGINE / "pyproject.toml"),
            "--extra",
            extra,
            "--python-version",
            "3.12",
            "--no-python-downloads",
            "--no-annotate",
            "--no-header",
            "--quiet",
            "-o",
            str(output),
            *options,
        ],
        check=True,
    )
    if extra == "runtime-cpu" and output.read_text().splitlines() != CPU_LOCK.read_text().splitlines():
        raise SystemExit("Update engine/windows-cpu.lock to match the runtime-cpu dependency graph.")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            str(output),
            "--no-deps",
            "--disable-pip",
            "--strict",
            "--progress-spinner",
            "off",
            "--format",
            "json",
        ],
        stdout=subprocess.PIPE,
        check=False,
    )
    packages = json.loads(result.stdout)["dependencies"]
    if not packages or any("skip_reason" in pkg for pkg in packages):
        raise SystemExit(f"Incomplete audit of {extra}")
    findings = [pkg for pkg in packages if pkg["vulns"]]
    if result.returncode != int(bool(findings)):
        raise SystemExit(f"Unexpected pip-audit exit code {result.returncode} for {extra}")
    passed = True
    for pkg in findings:
        ids = sorted({v["id"] for v in pkg["vulns"]})
        legacy = set(ids) <= KNOWN_ADVISORIES.get((extra, pkg["name"], pkg["version"]), set())
        level = "warning" if legacy else "error"
        print(f"::{level}::{extra} {pkg['name']} {pkg['version']} has advisories {', '.join(ids)}")
        passed &= legacy
    print(f"Checked {len(packages)} packages for {extra}")
    return passed


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        results = [
            audit(extra, Path(directory) / f"{extra}.txt")
            for extra in ("dev", "runtime-cpu", "runtime-gpu", "runtime-dml")
        ]
        sys.exit(0 if all(results) else 1)
