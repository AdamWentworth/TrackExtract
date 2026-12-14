# Development

## Toolchains

This repo pins local toolchain intent with:

- `.nvmrc`: Node 24
- `.python-version`: Python 3.12
- `rust-toolchain.toml`: stable Rust with `rustfmt` and `clippy`

## Setup

Install JavaScript dependencies:

```bash
npm install
```

Create the managed Python engine environment:

```bash
scripts/setup-trackextract-engine.sh
```

Windows PowerShell uses the native setup entrypoint:

```powershell
scripts/setup-trackextract-engine.ps1
```

Local overrides are supplied as shell environment variables. The project does
not load a committed `.env.example`; keeping those values explicit avoids
confusion between Vite, npm scripts, Rust, and Python subprocesses.

## Python Dependencies

Python package metadata lives in `engine/pyproject.toml`. Track Extract does not
keep a separate `requirements.txt` because that would duplicate dependency
state and drift from the installable package metadata.

The managed local virtual environments are generated folders:

- `.venv-trackextract-engine`: development runtime used by the Tauri bridge.
- `.venv-python-tests`: test/lint/format environment used by scripts.

Both are ignored by git. Recreate them with the setup or test scripts instead
of committing them.

Runtime provider dependencies are optional package extras:

```bash
python -m pip install -e "engine[runtime-cpu]"
python -m pip install -e "engine[runtime-gpu]"
python -m pip install -e "engine[runtime-dml]"
```

Use the setup scripts for GPU environments. PyPI's default Windows PyTorch
package is CPU-only, so the scripts install the aligned CUDA 11.8 wheels and
validate a real CUDA tensor operation. Directly installing `runtime-gpu` does
not select PyTorch's separate CUDA package index.

The setup script chooses the matching extra from
`TRACKEXTRACT_AUDIO_SEPARATOR_EXTRA`.

Examples:

```bash
TRACKEXTRACT_AUDIO_SEPARATOR_EXTRA=gpu scripts/setup-trackextract-engine.sh
TRACKEXTRACT_ENGINE_PYTHON=/absolute/path/to/python npm run tauri:dev
TRACKEXTRACT_TEST_NETWORK=1 npm run test:all
```

```powershell
scripts/setup-trackextract-engine.ps1 -Runtime gpu
$env:TRACKEXTRACT_ENGINE_PYTHON = "$PWD\.venv-trackextract-engine\Scripts\python.exe"
npm run tauri:dev
```

## Python dependency audits

Use a separate Python 3.12 virtual environment for audit and packaging tools.

```powershell
python -m pip install uv==0.13.15 pip-audit==2.10.1
python scripts/audit-python.py
```

The security job resolves the development extra, three platform-specific CPU
runtimes, Windows CUDA 11.8 and DirectML separately, including transitive
dependencies. It checks each CPU graph against its `engine/*-cpu.lock` file.
Only the listed PyTorch advisories for the older CUDA and DirectML versions
produce warnings. New
findings, missing audit data and lock drift fail the job. Prefer CPU for now.

Refresh each release lock after changing provider versions. Use the corresponding
platform from `scripts/audit-python.py`, with `--torch-backend cpu` on Linux and
`MACOSX_DEPLOYMENT_TARGET=15.0` on macOS. For example, on Windows run

```powershell
python -m uv pip compile engine/pyproject.toml --extra runtime-cpu --python-platform windows --python-version 3.12 --no-header --no-annotate --upgrade -o engine/windows-cpu.lock
```

## Windows x64 portable preview

Build on Windows x64 with the development toolchains above, Visual Studio C++
Build Tools (including the x64 CRT redistributables) and the audit tools.

```powershell
npm ci
python scripts/audit-python.py
npm run package:windows
Expand-Archive .artifacts/TrackExtract-Windows-x64.zip -DestinationPath .artifacts/preview
python scripts/test-desktop-package.py ".artifacts/preview/Track Extract"
```

The build stages a fresh CPython 3.12.16 runtime, installs the locked CPU
dependencies and the engine, verifies the FFmpeg archive checksum, and writes a
ZIP and SHA-256 file under `.artifacts`. The Windows release executable expects
`runtime` and `ffmpeg` next to it. Distribute the complete ZIP. A raw Tauri build
or installer alone omits those directories. Development still uses the managed
virtual environment. The preview uses the system WebView2 runtime.

The smoke test checks provider imports, bootstrap and synthetic WAV import with
system Python and FFmpeg off the child process search path. Add `--render` to
download the default model into a temporary cache, run a two-second CPU split
and verify both FLAC exports. Normal use caches models in the user's profile.
Model weights and user projects are excluded from the ZIP. Publish the
corresponding FFmpeg and LAME sources and build recipe alongside the binaries.

## macOS and Linux packages

Use the **Desktop packages** workflow to build on native runners. Each job
checks the CPU lock, packages the release, then tests the installed or extracted
files before uploading an artifact and its SHA-256 digest. The workflow does
not publish a GitHub release.

On an Apple Silicon Mac with macOS 15 or an Ubuntu 24.04 x64 build machine,
install the dependencies listed in `.github/workflows/packages.yml` and run
`bash scripts/package-unix.sh`. Use a disposable Linux runner because the
test installs the generated Debian package with apt. The script builds FFmpeg
and LAME from the checksum-verified source archive attached to Preview 1.

The Mac build places the runtime in the app's Resources directory, applies an
ad-hoc signature and verifies the app on a mounted, read-only DMG. The Debian
build installs the runtime under `/usr/lib/Track Extract` and uses the desktop
libraries declared by Tauri. Both builds include their own CPU Python environment
and media tools. Keep the Python runtime version, site-packages path and lock
targets aligned when updating Python.

The package check runs the executable with `--check-runtime` to resolve its
resources and start the engine without a window. The render test then invokes
the packaged engine with temporary project and cache directories. The regular
CI matrix tests source code separately.

## Project Output

Projects use predictable DAW-friendly folders:

```text
Track Extract Projects/
  Artist - Song/
    original/
    stems/
      Artist - Song - Vocals.wav
      Artist - Song - Drums.wav
      Artist - Song - Bass.wav
      Artist - Song - Guitar.wav
      Artist - Song - Piano.wav
      Artist - Song - Other.wav
    renders/
    logs/
    session.json
```

Clear stems removes the workspace previews while keeping the audio files for DAWs
that reference them. New renders preserve previous files, adding a numeric suffix
such as `Artist - Song - Drums 2.wav` when a filename already exists. External
workers render in per-job folders under `logs/` before publishing the completed
files into `stems/`.

## Automation Scripts

The `scripts/` directory is intentional. This repo spans npm, Tauri/Rust,
Python packaging, and generated model metadata, so package scripts delegate to
small shell or Node helpers when the command would be brittle or unreadable
inline.

Most day-to-day entrypoints still go through `package.json`:

```bash
npm run check
npm run test:engine
npm run test:rust
npm run test:performance
npm run models:build
```

## Running

Browser-only UI iteration:

```bash
npm run dev:browser
```

The browser tab is not a separate mock app when it runs on port `1420`. Vite exposes a development-only Track Extract bridge at `/__trackextract_dev/*`, so browser commands use the real Python engine. The Tauri window uses its native command bridge, while both surfaces share persisted project/session state. Browser file imports are uploaded to the local dev bridge first; desktop-selected files use their native paths directly.

Tauri desktop development:

```bash
npm run tauri:dev
```

The repo's npm Tauri scripts run through `scripts/tauri-env.sh`, which strips Snap VS Code's GTK/GIO environment before
launching Tauri. Raw `tauri dev` commands from Snap VS Code terminals may still hit a `libpthread` symbol lookup error.

## Checks

Common commands:

```bash
npm run format
npm run format:check
npm run lint
npm run test:all
npm run test:performance
npm run check
```

`npm run check` runs formatting checks, linters, registry validation, Python engine tests, frontend tests, the production frontend build, Rust clippy, and Rust tests.

`npm run test:performance` runs a real 8 MiB browser drag-and-drop import through the development bridge and enforces explicit budgets for visible feedback, project readiness, source buffering, waveform decoding, and playback start. CI runs it separately after installing Chromium.

Network model URL checks are opt-in:

```bash
TRACKEXTRACT_TEST_NETWORK=1 npm run test:all
```
