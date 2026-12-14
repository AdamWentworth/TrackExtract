"""Common inputs to native desktop packages."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".artifacts"
PYTHON = "3.12.16"
UV = [sys.executable, "-m", "uv"]


def install_runtime(stage, lock):
    subprocess.run(
        [
            *UV,
            "python",
            "install",
            PYTHON,
            "--no-bin",
            *(["--no-registry"] if sys.platform == "win32" else []),
            "--install-dir",
            stage,
        ],
        check=True,
    )
    runtime = next(stage.glob(f"cpython-{PYTHON}-*"))
    python = runtime / ("python.exe" if sys.platform == "win32" else "bin/python3")
    site = runtime / ("Lib/site-packages" if sys.platform == "win32" else "lib/python3.12/site-packages")
    backend = ["--torch-backend", "cpu"] if sys.platform == "linux" else []
    subprocess.run(
        [
            *UV,
            "pip",
            "install",
            "--target",
            site,
            "--python",
            python,
            "--link-mode",
            "copy",
            *backend,
            "--no-deps",
            "-r",
            lock,
            ROOT / "engine",
        ],
        check=True,
    )
    subprocess.run([*UV, "pip", "check", "--python", python], check=True)
    return runtime


def notices(lock, media_source):
    yield "Track Extract uses FFmpeg. See ffmpeg/LICENSE.txt and the release source archive."
    yield media_source
    yield "Python and wheel licenses are included in the bundled runtime and site-packages directories."
    yield lock.read_text()
    version = subprocess.check_output(["rustc", "-vV"], text=True)
    target = next(line.split()[1] for line in version.splitlines() if line.startswith("host: "))
    metadata = json.loads(
        subprocess.check_output(
            [
                "cargo",
                "metadata",
                "--locked",
                "--format-version",
                "1",
                "--filter-platform",
                target,
            ]
        )
    )
    dependencies = [(Path(p["manifest_path"]).parent, p) for p in metadata["packages"] if p["source"]]
    for name, package in json.loads((ROOT / "package-lock.json").read_text())["packages"].items():
        if name and not package.get("dev"):
            dependencies.append((ROOT / name, dict(package, name=name.removeprefix("node_modules/"))))
    for directory, package in dependencies:
        yield f"{package['name']} {package['version']} ({package.get('license')})"
        for file in sorted(directory.iterdir()):
            if file.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")) and file.is_file():
                yield file.read_text(encoding="utf-8", errors="replace")
