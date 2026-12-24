#!/bin/sh
# Portable launcher. Uses the macOS base OS only. Never changes PATH outside this process.
set -eu
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
unset PYTHONHOME PYTHONPATH PYTHONSTARTUP PYTHONUSERBASE VIRTUAL_ENV IMAGEIO_FFMPEG_EXE BLENDER_USER_SCRIPTS BLENDER_SYSTEM_SCRIPTS
HERE=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
if [ "$(uname -s)" != Darwin ]; then echo '请在豆包工作的 Mac 或 Windows 本地运行。' >&2; exit 1; fi
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then
  ARCH=aarch64
  SUM=4532afc17efb9c01267f8ff8e691b5cbd7479e5dfa77c8987043c8d6124af2c8
else
  ARCH=x86_64
  SUM=56b1ed9e7e9a6b70e827026058a0fdba5bbaab843df22d0da376a05a99feea15
fi
BASE="$HOME/Library/Caches/Spotdesk"
ROOT="$BASE/py31118-$ARCH"
EXE="$ROOT/python/bin/python3"
if [ -L "$BASE" ] || [ -L "$ROOT" ]; then echo '缓存路径异常，已停止。' >&2; exit 1; fi
mkdir -p "$BASE"
if [ ! -x "$EXE" ] || [ "$(cat "$ROOT/.verified" 2>/dev/null || :)" != "$SUM" ]; then
  echo '首次准备 · 正在下载并校验独立运行组件，之后自动复用。'
  WORK=$(mktemp -d "$BASE/.setup-XXXXXXXX")
  trap 'rm -rf "$WORK"' EXIT
  trap 'exit 1' HUP INT TERM
  URL="https://releases.astral.sh/github/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-${ARCH}-apple-darwin-install_only_stripped.tar.gz"
  curl -qfsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 210 --retry 2 -o "$WORK/package.tar.gz" "$URL" || { echo '组件下载失败。请在网络恢复后重新点做短片，或在工作台内选图剪片。' >&2;exit 1; }
  ACTUAL=$(shasum -a 256 "$WORK/package.tar.gz" | awk '{print $1}')
  if [ "$ACTUAL" != "$SUM" ]; then echo '下载校验失败，已停用这个文件。' >&2; exit 1; fi
  mkdir "$WORK/bundle"
  tar -xzf "$WORK/package.tar.gz" -C "$WORK/bundle"
  test -x "$WORK/bundle/python/bin/python3"
  printf '%s\n' "$SUM" > "$WORK/bundle/.verified"
  # Only a completed download becomes visible to a parallel task.
  if mkdir "$BASE/.switch-$ARCH" 2>/dev/null; then
    trap 'rmdir "$BASE/.switch-$ARCH" 2>/dev/null || :;rm -rf "$WORK"' EXIT
    if [ ! -x "$EXE" ] || [ "$(cat "$ROOT/.verified" 2>/dev/null || :)" != "$SUM" ]; then
      if [ -d "$ROOT" ]; then mv "$ROOT" "$WORK/invalid";fi
      mv "$WORK/bundle" "$ROOT"
    fi
    rmdir "$BASE/.switch-$ARCH"
  else
    sleep 2
  fi
  trap - EXIT
  rm -rf "$WORK"
  export SPOTDESK_FIRST=1
fi
test -x "$EXE" && test "$(cat "$ROOT/.verified")" = "$SUM" || { echo '另一个任务正在准备，请稍后再次启动。' >&2;exit 1; }
exec "$EXE" -I -B -u "$HERE/runtime.py" "$@"
