"""Exercise the extracted Windows engine without system Python, FFmpeg or a model cache."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package(app: Path, work: Path, render: bool):
    python = app / "runtime/python.exe"
    media = app / "ffmpeg/bin"
    environment = dict(
        os.environ,
        PATH=os.pathsep.join([str(media), str(Path(os.environ["SystemRoot"]) / "System32")]),
        TORCH_HOME=str(work / "torch"),
        NUMBA_CACHE_DIR=str(work / "numba"),
    )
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
            check=True,
        )
        return result.stdout

    def command(name, **args):
        payload = json.dumps({"context": context, "args": args})
        output = run(python, "-I", "-B", "-X", "utf8", "-m", "trackextract_engine", name, payload=payload)
        return json.loads(output.splitlines()[-1])

    assert (app / "Track Extract.exe").is_file()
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
    run(media / "ffmpeg.exe", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-ac", "2", clip)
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
                media / "ffprobe.exe", "-v", "error", "-show_entries", "format=duration", "-of", "json", file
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
