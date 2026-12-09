"""Unit tests for skills/generate-adrv9002-profile/scripts/adrv9002_profile_gen.py.

No wheel, no network: a stub `adrv9002` module is injected into sys.modules
with the exact ctypes field layout of the published 0.3.0 wheel
(adrv9002/__init__.py L77-184), so a change in the wheel's layout shows up
here as a test failure rather than as a silent mis-mapping on the board.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / "skills" / "generate-adrv9002-profile"
SCRIPT = SKILL_DIR / "scripts" / "adrv9002_profile_gen.py"
PRESETS = SKILL_DIR / "presets.json"


def _load_script():
    spec = importlib.util.spec_from_file_location("adrv9002_profile_gen", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_stub(generate=None):
    """Build a stub `adrv9002` module mirroring the wheel's ctypes layout."""

    class rx_radio_channel_config(ctypes.Structure):
        _fields_ = [
            ("enabled", ctypes.c_bool),
            ("adc_high_performance_mode", ctypes.c_bool),
            ("frequency_offset_correction_enable", ctypes.c_bool),
            ("analog_filter_power_mode", ctypes.c_uint8),
            ("analog_filter_biquad", ctypes.c_bool),
            ("analog_filter_bandwidth_hz", ctypes.c_uint32),
            ("channel_bandwidth_hz", ctypes.c_uint32),
            ("sample_rate_hz", ctypes.c_uint32),
            ("nco_enable", ctypes.c_bool),
            ("nco_frequency_hz", ctypes.c_int32),
            ("rf_port", ctypes.c_uint8),
        ]

    class tx_radio_channel_config(ctypes.Structure):
        _fields_ = [
            ("enabled", ctypes.c_bool),
            ("sample_rate_hz", ctypes.c_uint32),
            ("frequency_offset_correction_enable", ctypes.c_bool),
            ("analog_filter_power_mode", ctypes.c_uint8),
            ("channel_bandwidth_hz", ctypes.c_uint32),
            ("orx_enabled", ctypes.c_bool),
            ("elb_type", ctypes.c_uint8),
        ]

    class radio_config(ctypes.Structure):
        _fields_ = [
            ("ssi_lanes", ctypes.c_uint8),
            ("ddr", ctypes.c_bool),
            ("short_strobe", ctypes.c_bool),
            ("lvds", ctypes.c_bool),
            ("adc_rate_mode", ctypes.c_uint8),
            ("fdd", ctypes.c_bool),
            ("rx_config", rx_radio_channel_config * 2),
            ("tx_config", tx_radio_channel_config * 2),
        ]

    class clock_config(ctypes.Structure):
        _fields_ = [
            ("device_clock_frequency_khz", ctypes.c_uint32),
            ("device_clock_output_enable", ctypes.c_bool),
            ("device_clock_output_divider", ctypes.c_uint8),
            ("clock_pll_high_performance_enable", ctypes.c_bool),
            ("clock_pll_power_mode", ctypes.c_uint8),
            ("processor_clock_divider", ctypes.c_uint8),
        ]

    class adrv9002_config(ctypes.Structure):
        _fields_ = [("radio_cfg", radio_config), ("clk_cfg", clock_config)]

    stub = types.ModuleType("adrv9002")
    stub.rx_radio_channel_config = rx_radio_channel_config
    stub.tx_radio_channel_config = tx_radio_channel_config
    stub.radio_config = radio_config
    stub.clock_config = clock_config
    stub.adrv9002_config = adrv9002_config
    stub.calls = []

    def _generate(cfg):
        stub.calls.append(cfg)
        if generate is not None:
            return generate(cfg)
        return b'{"clocks": {"deviceClock_kHz": 38400}}', b"\x00\x01\x02stream"

    stub.generate_profile = _generate
    stub.iio_enabled = False
    return stub


@pytest.fixture
def stub(monkeypatch):
    s = _make_stub()
    monkeypatch.setitem(sys.modules, "adrv9002", s)
    return s


def _ref_config() -> dict:
    """The documented known-good config (examples.html, 'same as ref_profile.json')."""
    rx = {
        "enabled": True,
        "adc_high_performance_mode": True,
        "frequency_offset_correction_enable": False,
        "analog_filter_power_mode": 2,
        "analog_filter_biquad": False,
        "analog_filter_bandwidth_hz": 18000000,
        "channel_bandwidth_hz": 18000000,
        "sample_rate_hz": 30720000,
        "nco_enable": False,
        "nco_frequency_hz": 0,
        "rf_port": 0,
    }
    tx = {
        "enabled": True,
        "sample_rate_hz": 30720000,
        "frequency_offset_correction_enable": False,
        "analog_filter_power_mode": 2,
        "channel_bandwidth_hz": 18000000,
        "orx_enabled": True,
        "elb_type": 2,
    }
    return {
        "radio_cfg": {
            "adc_rate_mode": 3,
            "fdd": False,
            "lvds": True,
            "ssi_lanes": 2,
            "ddr": True,
            "short_strobe": True,
            "rx_config": [dict(rx), dict(rx)],
            "tx_config": [dict(tx), dict(tx)],
        },
        "clk_cfg": {
            "device_clock_frequency_khz": 38400,
            "clock_pll_high_performance_enable": True,
            "clock_pll_power_mode": 2,
            "processor_clock_divider": 1,
        },
    }


def _write_cfg(tmp_path: Path, cfg: dict, name="cfg.json") -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(cfg))
    return p


def _run(mod, tmp_path, capsys, cfg=None, extra=()):
    cfg = _ref_config() if cfg is None else cfg
    cfg_path = _write_cfg(tmp_path, cfg)
    argv = ["--config", str(cfg_path), "--out-dir", str(tmp_path / "out"), "--name", "t", *extra]
    rc = mod.main(argv)
    captured = capsys.readouterr()
    return rc, captured


def test_reflection_fills_nested_fields(stub, tmp_path, capsys):
    mod = _load_script()
    rc, out = _run(mod, tmp_path, capsys, extra=["--api-version", "68.16.2"])
    assert rc == 0, out.err
    cfg = stub.calls[0]
    assert cfg.radio_cfg.ssi_lanes == 2
    assert cfg.radio_cfg.lvds is True
    assert cfg.radio_cfg.rx_config[1].sample_rate_hz == 30720000
    assert cfg.radio_cfg.tx_config[0].elb_type == 2
    assert cfg.clk_cfg.device_clock_frequency_khz == 38400


def test_stdout_is_one_json_line_with_four_files(stub, tmp_path, capsys):
    mod = _load_script()
    rc, out = _run(mod, tmp_path, capsys, extra=["--api-version", "68.16.2"])
    assert rc == 0, out.err
    lines = [l for l in out.out.splitlines() if l.strip()]
    assert len(lines) == 1, out.out
    result = json.loads(lines[0])
    for key in ("profile_path", "stream_path", "config_path", "meta_path"):
        assert Path(result[key]).exists(), key
    assert result["api_version"] == "68.16.2"
    assert result["stream_bytes"] == 9
    assert json.loads(Path(result["profile_path"]).read_text())["clocks"]["deviceClock_kHz"] == 38400
    assert Path(result["stream_path"]).read_bytes() == b"\x00\x01\x02stream"
    meta = json.loads(Path(result["meta_path"]).read_text())
    assert meta["api_version"] == "68.16.2"
    assert set(meta["sha256"]) == {"profile", "stream", "config"}
    assert json.loads(Path(result["config_path"]).read_text()) == _ref_config()


@pytest.mark.parametrize(
    "mutate, needle",
    [
        (lambda c: c["radio_cfg"]["tx_config"][1].update(enabled=True) or c["radio_cfg"]["rx_config"][1].update(enabled=False), "TX2"),
        (lambda c: c["radio_cfg"].update(lvds=True, ssi_lanes=4), "ssi_lanes"),
        (lambda c: c["radio_cfg"].update(lvds=False, ssi_lanes=2), "ssi_lanes"),
        (lambda c: c["radio_cfg"].update(adc_rate_mode=0), "adc_rate_mode"),
        (lambda c: c["clk_cfg"].update(processor_clock_divider=3), "processor_clock_divider"),
        (lambda c: c["radio_cfg"]["rx_config"][0].update(bogus_field=1), "bogus_field"),
        (lambda c: c["radio_cfg"]["rx_config"][0].update(sample_rate_hz=30720000.0), "sample_rate_hz"),
        (lambda c: c["radio_cfg"]["tx_config"][0].update(channel_bandwidth_hz=-1), "channel_bandwidth_hz"),
        (lambda c: c["radio_cfg"].update(lvds=1), "lvds"),
    ],
)
def test_validation_rejects_bad_configs_before_generating(stub, tmp_path, capsys, mutate, needle):
    mod = _load_script()
    cfg = _ref_config()
    mutate(cfg)
    rc, out = _run(mod, tmp_path, capsys, cfg=cfg)
    assert rc == 3, out
    assert needle in out.err
    assert stub.calls == [], "generate_profile must not be called on an invalid config"
    assert out.out.strip() == ""


def test_mismatched_rx_rates_only_warn(stub, tmp_path, capsys):
    mod = _load_script()
    cfg = _ref_config()
    cfg["radio_cfg"]["rx_config"][1]["sample_rate_hz"] = 15360000
    cfg["radio_cfg"]["tx_config"][1]["sample_rate_hz"] = 15360000
    rc, out = _run(mod, tmp_path, capsys, cfg=cfg)
    assert rc == 0
    assert "warning" in out.err.lower() and "sample_rate_hz" in out.err


def test_empty_stream_fails_unless_allowed(monkeypatch, tmp_path, capsys):
    s = _make_stub(generate=lambda cfg: (b"{}", b""))
    monkeypatch.setitem(sys.modules, "adrv9002", s)
    mod = _load_script()
    rc, out = _run(mod, tmp_path, capsys)
    assert rc == 4 and "stream" in out.err
    rc, out = _run(mod, tmp_path, capsys, extra=["--allow-empty-stream"])
    assert rc == 0


def test_library_oserror_maps_to_exit_2_with_errno(monkeypatch, tmp_path, capsys):
    def boom(cfg):
        raise OSError(138, "Unknown error 138")

    s = _make_stub(generate=boom)
    monkeypatch.setitem(sys.modules, "adrv9002", s)
    mod = _load_script()
    rc, out = _run(mod, tmp_path, capsys)
    assert rc == 2
    assert "138" in out.err
    assert out.out.strip() == ""


def test_api_version_must_match_the_venv_record(stub, tmp_path, capsys, monkeypatch):
    """A 68.16.2 venv asked to stamp 68.20.12 would produce a wrong-API profile that the loader's
    guard then waves through — refuse instead."""
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    (tmp_path / "adrv9002-wheel.json").write_text(json.dumps({"api_version": "68.16.2", "wheel_api_version": "68.16.2"}))
    mod = _load_script()
    rc, out = _run(mod, tmp_path, capsys, extra=["--api-version", "68.20.12"])
    assert rc == 3 and "68.16.2" in out.err and "68.20.12" in out.err
    assert stub.calls == []
    rc, out = _run(mod, tmp_path, capsys, extra=["--api-version", "68.16.2"])
    assert rc == 0, out.err
    rc, out = _run(mod, tmp_path, capsys)  # no flag: taken from the venv record
    assert rc == 0 and json.loads(out.out.strip())["api_version"] == "68.16.2"


def test_preset_flag_uses_bundled_presets(stub, tmp_path, capsys):
    mod = _load_script()
    rc = mod.main(["--preset", "lte_20_lvds2", "--out-dir", str(tmp_path), "--api-version", "68.16.2"])
    out = capsys.readouterr()
    assert rc == 0, out.err
    result = json.loads(out.out.strip())
    assert Path(result["profile_path"]).name == "lte_20_lvds2_api68.16.2.json"
    assert stub.calls[0].radio_cfg.rx_config[0].sample_rate_hz == 30720000


def test_every_bundled_preset_passes_validation(stub):
    mod = _load_script()
    presets = json.loads(PRESETS.read_text())
    assert "lte_20_lvds2" in presets
    for name, entry in presets.items():
        assert entry["source"], f"preset {name} must cite where its numbers come from"
        problems = mod.validate_config(entry["config"])
        assert problems == [], f"preset {name}: {problems}"


def test_list_presets(stub, capsys):
    mod = _load_script()
    assert mod.main(["--list-presets"]) == 0
    assert "lte_20_lvds2" in capsys.readouterr().out
