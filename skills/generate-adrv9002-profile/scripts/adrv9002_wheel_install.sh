#!/usr/bin/env bash
# Download the license-gated libadrv9002-iio Python wheel for one driver API
# version and install it into a dedicated venv (~/.venvs/adrv9002-api<API>).
#
#   bash adrv9002_wheel_install.sh --api 68.16.2 --accept-license
#   bash adrv9002_wheel_install.sh --api 68.16.2 --dry-run        # print URL/venv only
#   bash adrv9002_wheel_install.sh --api 68.16.2 --accept-license --wheel ~/Downloads/adrv9002-0.3.0-cp312-cp312-linux_x86_64.whl
#
# --accept-license is mandatory for anything but --dry-run: the wheel is
# distributed under ADI's proprietary library license
# (https://github.com/analogdevicesinc/libadrv9002-iio/blob/main/LICENSE_library.pdf)
# and the Downloads page gates the links behind an "I agree" checkbox. Only
# pass the flag after the user has said yes.
#
# Installs with --no-deps on purpose: the wheel's pylibiio dependency breaks
# the import (see adrv9002_profile_gen.py's docstring); the generator script
# does not need pylibiio.
set -euo pipefail

LIB_VERSION="0.3.0"
COMMIT="ba5001cc3dc0b78ed668be39900331916a95a06e"
BASE="https://packages.analog.com/public/raw/versions"
KNOWN_APIS="68.10.1 68.13.7 68.14.10 68.16.2 68.20.12"   # board/driver API versions accepted

api="" os_tag="" venv="" wheel="" python_bin="python3" accept=0 dry_run=0

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//' >&2; }
die() { echo "error: $*" >&2; exit "${2:-1}"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --api) api="$2"; shift 2 ;;
    --os) os_tag="$2"; shift 2 ;;
    --venv) venv="$2"; shift 2 ;;
    --wheel) wheel="$2"; shift 2 ;;
    --python) python_bin="$2"; shift 2 ;;
    --accept-license) accept=1; shift ;;
    --dry-run) dry_run=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

[ -n "$api" ] || die "--api <68.10.1|68.16.2|68.20.12> is required (read it from the board's api_version debug attribute)"
case " $KNOWN_APIS " in
  *" $api "*) ;;
  *) die "unknown API version '$api'; supported driver API versions: $KNOWN_APIS" ;;
esac
# The downloads page publishes one wheel per *wheel* API; 68.16.2 serves 68.13.7 and 68.14.10.
# The venv and all recorded api_version values use the board's version; only the URL uses wheel_api.
case "$api" in
  68.13.7|68.14.10) wheel_api="68.16.2" ;;
  *) wheel_api="$api" ;;
esac

# Platform tuple -> (python tag, wheel platform). From the downloads page: one wheel per OS.
if [ -z "$os_tag" ]; then
  arch="$(uname -m)"
  pyver="$("$python_bin" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
  case "$arch:$pyver" in
    x86_64:3.12) os_tag=ubuntu24 ;;
    x86_64:3.10) os_tag=ubuntu22 ;;
    aarch64:3.11) os_tag=arm64 ;;
    armv7l:3.11) os_tag=armv7 ;;
    *) die "no published wheel for $arch with Python $pyver; wheels exist for x86_64+3.12 (ubuntu24), x86_64+3.10 (ubuntu22), aarch64+3.11 (arm64), armv7l+3.11 (armv7) — pass --python <interpreter of that version> or --os to override" ;;
  esac
fi
case "$os_tag" in
  ubuntu24) cp=cp312; plat=linux_x86_64 ;;
  ubuntu22) cp=cp310; plat=linux_x86_64 ;;
  arm64)    cp=cp311; plat=linux_aarch64 ;;
  armv7)    cp=cp311; plat=linux_armv7l ;;
  *) die "unknown --os '$os_tag' (ubuntu24|ubuntu22|arm64|armv7)" ;;
esac

wheel_name="adrv9002-${LIB_VERSION}-${cp}-${cp}-${plat}.whl"
url="${BASE}/v${wheel_api}-${os_tag}-v${LIB_VERSION}-${COMMIT}/${wheel_name}"
[ -n "$venv" ] || venv="${HOME}/.venvs/adrv9002-api${api}"

if [ "$dry_run" -eq 1 ]; then
  printf '{"api_version": "%s", "wheel_api_version": "%s", "os": "%s", "url": "%s", "wheel": "%s", "venv": "%s", "python": "%s"}\n' \
    "$api" "$wheel_api" "$os_tag" "$url" "$wheel_name" "$venv" "$python_bin"
  exit 0
fi

[ "$accept" -eq 1 ] || die "refusing to download: pass --accept-license only after the user has accepted ADI's libadrv9002-iio license (${url})" 2

command -v curl >/dev/null || die "curl is required (apt install curl)"
command -v sha256sum >/dev/null || die "sha256sum is required (coreutils)"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

if [ -z "$wheel" ]; then
  echo "downloading $url" >&2
  curl -fL --retry 3 -o "$tmp/$wheel_name" "$url" || die "download failed (HTTP error); open the Downloads page, accept the license there and pass the wheel with --wheel"
  wheel="$tmp/$wheel_name"
fi
[ -f "$wheel" ] || die "wheel not found: $wheel"
sha="$(sha256sum "$wheel" | cut -d' ' -f1)"

if [ ! -x "$venv/bin/python" ]; then
  "$python_bin" -m venv "$venv" || die "could not create venv at $venv (on Debian/Ubuntu: apt install python3-venv, or pass --python <interpreter>)"
fi
"$venv/bin/pip" install --quiet --no-deps --force-reinstall "$wheel" >&2 || die "pip install failed"

cat > "$venv/adrv9002-wheel.json" <<JSON
{"api_version": "$api", "wheel_api_version": "$wheel_api", "library_version": "$LIB_VERSION", "os": "$os_tag", "url": "$url", "wheel": "$wheel_name", "sha256": "$sha", "installed_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"}
JSON

"$venv/bin/python" "$script_dir/adrv9002_profile_gen.py" --self-test >&2 || die "wheel installed but the library does not load; check glibc/OS match for $os_tag"
cat "$venv/adrv9002-wheel.json"
