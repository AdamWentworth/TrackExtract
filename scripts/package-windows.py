"""Build a portable x64 ZIP from the Tauri release executable and a fresh CPU runtime."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".artifacts"
PYTHON = "3.12.16"
UV = [sys.executable, "-m", "uv"]
FFMPEG = "ffmpeg-n8.1.4-18-g22b33bc196-win64-lgpl-shared-8.1"
FFMPEG_URL = f"https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-13-12-49/{FFMPEG}.zip"
FFMPEG_SHA256 = "592f2e69cfe0ba612b2f2335cb6dbc01b08894271ad71fcef000d44d088e8786"


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def add_ffmpeg(archive):
    path = OUTPUT / f"{FFMPEG}.zip"
    if not path.exists():
        with (
            urllib.request.urlopen(FFMPEG_URL, timeout=90) as response,
            path.open("wb") as file,
        ):
            shutil.copyfileobj(response, file)
    if digest(path) != FFMPEG_SHA256:
        raise SystemExit(f"Unexpected FFmpeg checksum for {path}")
    with ZipFile(path) as source:
        for name in source.namelist():
            relative = name.removeprefix(f"{FFMPEG}/")
            if relative == "LICENSE.txt" or (
                relative.startswith("bin/") and relative.endswith((".dll", "ffmpeg.exe", "ffprobe.exe"))
            ):
                archive.writestr(f"Track Extract/ffmpeg/{relative}", source.read(name))


def add_runtime(archive, stage):
    subprocess.run(
        [
            *UV,
            "python",
            "install",
            PYTHON,
            "--no-bin",
            "--no-registry",
            "--install-dir",
            stage,
        ],
        check=True,
    )
    runtime = stage / f"cpython-{PYTHON}-windows-x86_64-none"
    python = runtime / "python.exe"
    site = runtime / "Lib/site-packages"
    lock = ROOT / "engine/windows-cpu.lock"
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
            "--no-deps",
            "-r",
            lock,
            ROOT / "engine",
        ],
        check=True,
    )
    subprocess.run([*UV, "pip", "check", "--python", python], check=True)
    # Restrict all child interpreters to the extracted runtime, including worker scripts.
    (runtime / "python312._pth").write_text(".\nDLLs\nLib\nLib/site-packages\n", encoding="ascii")
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output(
        [
            vswhere,
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        text=True,
    ).strip()
    redist = sorted(Path(vs).glob("VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT"))
    if not redist:
        raise SystemExit("Install the x64 Visual C++ redistributable files with Visual Studio Build Tools.")
    for dll in redist[-1].glob("*.dll"):
        shutil.copy2(dll, runtime / dll.name)

    for file in sorted(runtime.rglob("*")):
        relative = file.relative_to(runtime).as_posix()
        if relative.startswith(
            (
                "Scripts/",
                "include/",
                "libs/",
                "Lib/site-packages/torch/include/",
                "Lib/site-packages/bin/",
                "Lib/site-packages/pip/",
                "Lib/site-packages/pip-",
            )
        ):
            continue
        if file.name in {"direct_url.json", "uv_cache.json", "uv_build.json", ".lock"}:
            continue
        if file.is_file() and file.suffix not in {".pyc", ".whl"} and "__pycache__" not in file.parts:
            archive.write(file, f"Track Extract/runtime/{relative}")


def notices():
    yield "Track Extract uses FFmpeg (LGPL v3 or later). See ffmpeg/LICENSE.txt and the release source archive."
    yield FFMPEG_URL
    yield "Python and wheel licenses are included in runtime/ and runtime/Lib/site-packages/."
    yield (ROOT / "engine/windows-cpu.lock").read_text()
    metadata = json.loads(
        subprocess.check_output(
            [
                "cargo",
                "metadata",
                "--locked",
                "--format-version",
                "1",
                "--filter-platform",
                "x86_64-pc-windows-msvc",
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


def main():
    if sys.platform != "win32":
        raise SystemExit("Build the Windows x64 package on Windows.")
    OUTPUT.mkdir(exist_ok=True)
    path = OUTPUT / "TrackExtract-Windows-x64.zip"
    staging = path.with_suffix(".tmp")
    with (
        tempfile.TemporaryDirectory() as directory,
        ZipFile(staging, "w", ZIP_DEFLATED, compresslevel=5) as archive,
    ):
        archive.write(ROOT / "target/release/trackextract.exe", "Track Extract/Track Extract.exe")
        archive.write(ROOT / "LICENSE", "Track Extract/LICENSE.txt")
        archive.writestr("Track Extract/Third-party notices.txt", "\n\n".join(notices()))
        add_ffmpeg(archive)
        add_runtime(archive, Path(directory))
    staging.replace(path)
    checksum = f"{digest(path)}  {path.name}\n"
    path.with_suffix(".zip.sha256").write_text(checksum, encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    main()
