#!/usr/bin/env bash
# Build the two command-line tools from the same source archive as the Windows preview.
set -euo pipefail
output="$1"
work="$(mktemp -d)"
cd "$work"
curl --fail --location --retry 3 --silent --show-error \
  https://github.com/AdamWentworth/TrackExtract/releases/download/v0.1.0-preview.1/FFmpeg-8.1-sources.zip -o source.zip
echo '245696075d69524a6a07d87d0c59fe493a430565675a6f50f13e90d6b3a64c44  source.zip' | shasum -a 256 -c -
unzip -q source.zip
cd ffmpeg-source
mkdir -p "$output/bin" ffmpeg
tar -xf lame-r7153.tar.gz
tar -xf FFmpeg.tar.gz --strip-components=1 -C ffmpeg
(
  cd lame-r7153
  chmod +x configure
  bash configure --prefix="$work/lame" --disable-shared --disable-frontend --disable-decoder --with-pic
  make -j3
  make install
)
cd ffmpeg
./configure --disable-autodetect --disable-x86asm --disable-debug --disable-doc \
  --disable-everything --disable-ffplay --enable-libmp3lame \
  --extra-cflags="-I$work/lame/include" --extra-ldflags="-L$work/lame/lib" \
  --enable-protocol=file,pipe,fd --enable-indev=lavfi \
  --enable-filter=sine,anull,aformat,aresample,atrim,asetpts,volume,pan,amix \
  --enable-muxer=wav,flac,mp3,ipod,aiff,pcm_f32le,pcm_s16le,null \
  --enable-demuxer=wav,flac,mp3,mov,aiff,ogg,aac,asf,matroska,wv,pcm_f32le,pcm_s16le \
  --enable-parser=aac,flac,mpegaudio,opus,vorbis \
  --enable-decoder='pcm_*,flac,mp3,mp3float,aac,alac,opus,vorbis,wmav1,wmav2,wavpack' \
  --enable-encoder=pcm_s16le,pcm_s16be,pcm_f32le,flac,libmp3lame,aac
make -j3 ffmpeg ffprobe
cp ffmpeg ffprobe "$output/bin/"
cp COPYING.LGPLv2.1 "$output/LICENSE.txt"
"$output/bin/ffmpeg" -version
