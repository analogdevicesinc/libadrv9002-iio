"""Dry-run tests for skills/generate-adrv9002-profile/scripts/adrv9002_wheel_install.sh.

No network: --dry-run only prints the URL/venv it would use. The URL
pattern is the one documented on libadrv9002-iio's downloads page
(packages.analog.com/public/raw/versions/v<API>-<os>-v0.3.0-<commit>/...).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "generate-adrv9002-profile" / "scripts" / "adrv9002_wheel_install.sh"

URL_RE = re.compile(
    r"^https://packages\.analog\.com/public/raw/versions/"
    r"v(?P<api>68\.\d+\.\d+)-(?P<os>ubuntu24|ubuntu22|arm64|armv7)-v0\.3\.0-[0-9a-f]{40}/"
    r"adrv9002-0\.3\.0-(?P<cp>cp31[0-2])-(?P=cp)-(?P<plat>linux_x86_64|linux_aarch64|linux_armv7l)\.whl$"
)

# Board/driver API -> wheel API actually published (downloads.html: the
# 68.16.2 build "also covers v68.13.7, v68.14.10").
WHEEL_API = {"68.10.1": "68.10.1", "68.13.7": "68.16.2", "68.14.10": "68.16.2", "68.16.2": "68.16.2", "68.20.12": "68.20.12"}

EXPECTED = {
    "ubuntu24": ("cp312", "linux_x86_64"),
    "ubuntu22": ("cp310", "linux_x86_64"),
    "arm64": ("cp311", "linux_aarch64"),
    "armv7": ("cp311", "linux_armv7l"),
}


def _run(*args):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True)


@pytest.mark.parametrize("api", sorted(WHEEL_API))
@pytest.mark.parametrize("os_tag", sorted(EXPECTED))
def test_dry_run_prints_documented_url(api, os_tag, tmp_path):
    r = _run("--dry-run", "--api", api, "--os", os_tag, "--venv", str(tmp_path / "v"))
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout.strip())
    m = URL_RE.match(info["url"])
    assert m, info["url"]
    assert m["api"] == WHEEL_API[api] and m["os"] == os_tag
    assert info["wheel_api_version"] == WHEEL_API[api]
    assert (m["cp"], m["plat"]) == EXPECTED[os_tag]
    assert info["venv"] == str(tmp_path / "v")
    assert info["api_version"] == api


def test_refuses_without_license_acceptance(tmp_path):
    r = _run("--api", "68.16.2", "--os", "ubuntu24", "--venv", str(tmp_path / "v"))
    assert r.returncode == 2
    assert "accept-license" in r.stderr
    assert not (tmp_path / "v").exists()


def test_rejects_unknown_api_and_os(tmp_path):
    assert _run("--dry-run", "--api", "1.2.3", "--os", "ubuntu24").returncode != 0
    assert _run("--dry-run", "--api", "68.16.2", "--os", "fedora").returncode != 0
