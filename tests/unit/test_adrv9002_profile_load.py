"""Unit tests for skills/load-adrv9002-profile/scripts/adrv9002_profile_load.py.

A stub `iio` module stands in for pylibiio 0.x. The invariants under test
come straight from the driver doc (linux/docs/drivers/iio-transceiver/
adrv9002.rst L643-668): stream before profile, binary stream written in
full (pyadi-iio's write_stream truncates at the first NUL byte), and an
API-version guard before anything is written.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "load-adrv9002-profile" / "scripts" / "adrv9002_profile_load.py"

STREAM = b"\x7fELF\x00\x00binary\x00tail"
PROFILE = '{"clocks": {"deviceClock_kHz": 38400}}'


class _Attr:
    """A device attribute. `readback` fixes what reads return regardless of
    writes — the driver's profile_config readback is a key: value summary,
    not an echo of the JSON written to it."""

    def __init__(self, log, name, value="", readback=None):
        self._log, self.name, self._value, self._readback = log, name, value, readback

    @property
    def value(self):
        return self._value if self._readback is None else self._readback

    @value.setter
    def value(self, v):
        self._log.append(("attr", self.name, v))
        self._value = v


class _Chan:
    def __init__(self, log, attrs):
        self.attrs = {k: _Attr(log, k, v) for k, v in attrs.items()}


class _Dev:
    def __init__(self, log, api="68.16.2"):
        self._device = 0xDEADBEEF
        self.name = "adrv9002-phy"
        self.attrs = {
            "profile_config": _Attr(log, "profile_config", readback="SSI interface: LVDS\nDevice clk(Hz): 38400000\nDuplex Mode: TDD\n"),
        }
        self.debug_attrs = {"api_version": _Attr(log, "api_version", api)} if api is not None else {}
        self._chans = {
            ("voltage0", False): _Chan(log, {"sampling_frequency": "30720000", "rf_bandwidth": "18000000"}),
        }

    def find_channel(self, name, is_output=False):
        return self._chans.get((name, is_output))


def _make_iio(log, api="68.16.2", device_present=True):
    iio = types.ModuleType("iio")

    class Context:
        def __init__(self, uri):
            log.append(("context", uri))
            self.devices = [_Dev(log, api)] if device_present else []

        def set_timeout(self, ms):
            log.append(("timeout", ms))

        def find_device(self, name):
            for d in self.devices:
                if d.name == name:
                    return d
            return None

    class _Lib:
        def __init__(self):
            self.argtypes_set = None

        def iio_device_attr_write_raw(self, dev, attr, data, size):
            # real signature: (struct iio_device *, const char *attr, const void *src, size_t len)
            log.append(("raw", attr.decode(), bytes(data), size))
            return size

    iio.Context = Context
    iio._lib = _Lib()
    return iio


def _load_script():
    spec = importlib.util.spec_from_file_location("adrv9002_profile_load", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def files(tmp_path):
    s = tmp_path / "p.stream"
    p = tmp_path / "p.json"
    s.write_bytes(STREAM)
    p.write_text(PROFILE)
    return s, p


def _argv(files, *extra):
    s, p = files
    return ["--uri", "ip:10.0.0.146", "--stream", str(s), "--profile", str(p), *extra]


def test_writes_stream_raw_in_full_before_profile(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log))
    mod = _load_script()
    rc = mod.main(_argv(files, "--expect-api", "68.16.2"))
    out = capsys.readouterr()
    assert rc == 0, out.err
    writes = [e for e in log if e[0] in ("raw", "attr") and e[1] in ("stream_config", "profile_config")]
    assert [w[1] for w in writes] == ["stream_config", "profile_config"]
    assert writes[0][2] == STREAM and writes[0][3] == len(STREAM)
    assert writes[1][2] == PROFILE
    assert ("timeout", 30000) in log


def test_readback_json_shape(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log))
    mod = _load_script()
    assert mod.main(_argv(files)) == 0
    out = capsys.readouterr()
    result = json.loads(out.out.strip())
    assert result["api_version"] == "68.16.2"
    assert result["ssi_interface"] == "LVDS"
    assert result["device_clk_hz"] == 38400000
    assert result["duplex_mode"] == "TDD"
    assert result["rx0_sample_rate"] == 30720000
    assert result["rx0_rf_bandwidth"] == 18000000
    assert result["stream_bytes"] == len(STREAM)


def test_api_mismatch_aborts_before_any_write(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log, api="68.10.1"))
    mod = _load_script()
    rc = mod.main(_argv(files, "--expect-api", "68.16.2"))
    out = capsys.readouterr()
    assert rc == 3
    assert "68.10.1" in out.err and "68.16.2" in out.err
    assert not [e for e in log if e[0] in ("raw", "attr")]
    assert out.out.strip() == ""


def test_unreadable_api_version_fails_closed_when_expect_api_given(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log, api=None))
    mod = _load_script()
    rc = mod.main(_argv(files, "--expect-api", "68.16.2"))
    out = capsys.readouterr()
    assert rc == 3 and "cannot verify" in out.err
    assert not [e for e in log if e[0] in ("raw", "attr")]
    assert mod.main(_argv(files, "--expect-api", "68.16.2", "--force")) == 0


def test_rejects_libiio_1x_bindings(monkeypatch, files, capsys):
    log = []
    iio = _make_iio(log)
    del iio._lib.__class__.iio_device_attr_write_raw
    monkeypatch.setitem(sys.modules, "iio", iio)
    mod = _load_script()
    assert mod.main(_argv(files)) == 2
    assert "pylibiio" in capsys.readouterr().err


def test_force_overrides_api_mismatch(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log, api="68.10.1"))
    mod = _load_script()
    assert mod.main(_argv(files, "--expect-api", "68.16.2", "--force")) == 0
    assert [e for e in log if e[0] == "raw"]


def test_missing_device_lists_what_is_there(monkeypatch, files, capsys):
    log = []
    monkeypatch.setitem(sys.modules, "iio", _make_iio(log, device_present=False))
    mod = _load_script()
    rc = mod.main(_argv(files))
    out = capsys.readouterr()
    assert rc == 2
    assert "adrv9002-phy" in out.err
