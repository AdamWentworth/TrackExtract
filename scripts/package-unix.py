"""Stage the native CPU runtime for a macOS app or a Debian package."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from package_desktop import ROOT, install_runtime, notices


def stage_runtime(resources):
    platform = {"darwin": "macos", "linux": "linux"}[sys.platform]
    lock = ROOT / f"engine/{platform}-cpu.lock"
    resources.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        runtime = install_runtime(Path(directory), lock)

        def exclude(folder, names):
            relative = Path(folder).relative_to(runtime).as_posix()
            if relative == "bin":
                return [name for name in names if name not in {"python", "python3", "python3.12"}]
            if relative == "lib/python3.12/site-packages":
                return [name for name in names if name in {"pip", "bin", ".lock"} or name.startswith("pip-")]
            if relative == "lib/python3.12/site-packages/torch":
                return ["include"]
            return shutil.ignore_patterns("__pycache__", "*.pyc", "*.whl", "direct_url.json", "uv_*.json")(
                folder, names
            )

        shutil.copytree(runtime, resources / "runtime", symlinks=True, ignore=exclude)
    shutil.copy2(ROOT / "LICENSE", resources / "LICENSE.txt")
    source = "https://github.com/AdamWentworth/TrackExtract/releases/download/v0.1.0-preview.1/FFmpeg-8.1-sources.zip"
    (resources / "Third-party notices.txt").write_text("\n\n".join(notices(lock, source)), encoding="utf-8")
    subprocess.run(["bash", ROOT / "scripts/build-audio-tools.sh", resources / "ffmpeg"], check=True)


if __name__ == "__main__":
    stage_runtime(Path(sys.argv[1]).resolve())
