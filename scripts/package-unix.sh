#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="$PWD/.artifacts"
mkdir -p "$out"
work="$(mktemp -d)"
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    export MACOSX_DEPLOYMENT_TARGET=15.0
    npm run tauri -- build --ci --bundles app --config '{"bundle":{"resources":[],"macOS":{"minimumSystemVersion":"15.0"}}}'
    app="Track Extract.app"
    mkdir "$work/image"
    cp -R "target/release/bundle/macos/$app" "$work/image/"
    python scripts/package-unix.py "$work/image/$app/Contents/Resources"
    codesign --force --deep --sign - "$work/image/$app"
    ln -s /Applications "$work/image/Applications"
    package="$out/TrackExtract-macOS-arm64.dmg"
    hdiutil create -quiet -ov -format UDZO -srcfolder "$work/image" -volname "Track Extract" "$package"
    hdiutil attach -quiet -readonly -nobrowse -mountpoint "$work/mounted" "$package"
    trap 'hdiutil detach "$work/mounted"' EXIT
    codesign --verify --deep --strict "$work/mounted/$app"
    extracted="$work/mounted/$app"
    ;;
  Linux-x86_64)
    npm run tauri -- build --ci --bundles deb --config '{"bundle":{"resources":[]}}'
    dpkg-deb --raw-extract target/release/bundle/deb/*_amd64.deb "$work/root"
    python scripts/package-unix.py "$work/root/usr/lib/Track Extract"
    (
      cd "$work/root"
      du -sk usr | awk '{print $1}' | xargs -I{} sed -i 's/^Installed-Size:.*/Installed-Size: {}/' DEBIAN/control
      find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums
    )
    package="$out/TrackExtract-Linux-amd64.deb"
    dpkg-deb --build --root-owner-group -Zxz -z3 "$work/root" "$package"
    sudo apt-get install -y "$package"
    extracted="/"
    ;;
  *) echo "Expected an Apple Silicon Mac or an x64 Debian build host." >&2; exit 1 ;;
esac
python scripts/test-desktop-package.py "$extracted" --render
cd "$out"
shasum -a 256 "$(basename "$package")" > "$package.sha256"
