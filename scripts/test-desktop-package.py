"""Exercise a native package without a developer environment or an existing model cache."""

import argparse
import json
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package_paths(path: Path):
    if sys.platform == "darwin":
        contents = path / "Contents"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        return contents / "MacOS" / info["CFBundleExecutable"], contents / "Resources"
    if sys.platform == "linux":
        return path / "usr/bin/trackextract", path / "usr/lib/Track Extract"
    return path / "Track Extract.exe", path


def test_package(path: Path, work: Path, render: bool):
    executable, app = package_paths(path)
    windows = sys.platform == "win32"
    python = app / ("runtime/python.exe" if windows else "runtime/bin/python3")
    media = app / "ffmpeg/bin"
    suffix = ".exe" if windows else ""
    system = [str(Path(os.environ["SystemRoot"]) / "System32")] if windows else ["/usr/bin", "/bin"]
    environment = dict(
        os.environ,
        PATH=os.pathsep.join([str(media), *system]),
        TORCH_HOME=str(work / "torch"),
        NUMBA_CACHE_DIR=str(work / "numba"),
    )
    if not windows:
        environment["SSL_CERT_FILE"] = str(app / "runtime/lib/python3.12/site-packages/certifi/cacert.pem")
        environment["HOME"] = str(work)
        environment.pop("LD_LIBRARY_PATH", None)
        environment.pop("DYLD_LIBRARY_PATH", None)
    context = {
        "appDataDir": str(work / "data"),
        "projectRoot": str(work / "projects"),
        "repoRoot": str(app),
        "bundledModels": (ROOT / "resources/models.json").read_text(encoding="utf-8"),
        "bundledWorkflows": (ROOT / "resources/workflows.json").read_text(encoding="utf-8"),
    }

    def run(*args, payload=None):
        result = subprocess.run(
            args,
            cwd=app,
            env=environment,
            input=payload,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            timeout=600,
        )
        if result.returncode:
            print(result.stdout[-4000:], file=sys.stderr)
            result.check_returncode()
        return result.stdout

    def command(name, **args):
        payload = json.dumps({"context": context, "args": args})
        output = run(python, "-I", "-B", "-X", "utf8", "-m", "trackextract_engine", name, payload=payload)
        return json.loads(output.splitlines()[-1])

    assert executable.is_file()
    run(executable, "--check-runtime")
    run(
        python,
        "-I",
        "-B",
        "-c",
        "from demucs.pretrained import get_model; from audio_separator.separator import Separator",
    )
    state = command("bootstrap_app")
    assert state["models"] and state["workflows"]
    clip = work / "Prélude test.wav"
    ffmpeg = media / f"ffmpeg{suffix}"
    run(ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-ac", "2", clip)
    # Demucs decodes to interleaved, little-endian float samples before separation.
    raw = work / "samples.f32"
    run(ffmpeg, "-v", "error", "-i", clip, "-f", "f32le", raw)
    assert raw.stat().st_size == 2 * 44100 * 2 * 4
    project = command("import_audio_files", paths=[str(clip)])
    assert project["originalFiles"][0]["sampleRate"] == 44100
    print("Both providers loaded. Registry bootstrap and audio import passed.", flush=True)
    if render:
        job = command(
            "enqueue_separation",
            task="vocals_instrumental",
            modelId="demucs_htdemucs_vocals_instrumental",
            options={"device": "cpu", "demucsShifts": 0},
        )
        result = command("start_job", jobId=job["id"])
        assert result["type"] == "result" and len(result["payload"]["stems"]) == 2
        files = command("export_stems", format="flac")
        assert len(files) == 2
        for file in files:
            duration = run(
                media / f"ffprobe{suffix}", "-v", "error", "-show_entries", "format=duration", "-of", "json", file
            )
            assert abs(float(json.loads(duration)["format"]["duration"]) - 2) < 0.05
        print("CPU render and two FLAC exports passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    parser.add_argument("--render", action="store_true", help="Download Demucs and run a two-second CPU render")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        test_package(options.app.resolve(), Path(directory), options.render)
