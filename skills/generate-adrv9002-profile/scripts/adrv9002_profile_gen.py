#!/usr/bin/env python3
"""Generate an ADRV9002-family profile JSON + stream binary with libadrv9002-iio.

Run with the interpreter of the per-API-version venv created by
adrv9002_wheel_install.sh (e.g. ~/.venvs/adrv9002-api68.16.2/bin/python).

    adrv9002_profile_gen.py --preset lte_20_lvds2 --api-version 68.16.2
    adrv9002_profile_gen.py --config my.config.json --out-dir ./adrv9002_profiles --name my

The config JSON mirrors the wheel's Python objects field for field:

    {"radio_cfg": {"ssi_lanes": 2, ..., "rx_config": [{...}, {...}], "tx_config": [{...}, {...}]},
     "clk_cfg":   {"device_clock_frequency_khz": 38400, ...}}

stdout carries exactly one JSON line with the written paths; everything else
(library chatter, warnings, errors) goes to stderr. Exit codes: 0 ok,
1 usage, 2 library error (errno in stderr), 3 config validation, 4 empty stream.

Why the import dance in load_adrv9002(): the published 0.3.0 wheel bundles the
shared libraries under adrv9002/libs/ but looks them up with
ctypes.util.find_library, which never searches there; and its `import iio`
guard is broken both ways (with pylibiio importable it binds a symbol the
non-IIO build lacks, without it a type annotation raises NameError). Preloading
the libraries by absolute path and offering a stub `iio` that lacks
`_ContextPtr` makes the module import cleanly without pylibiio.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import ctypes.util
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

PRESETS_PATH = Path(__file__).resolve().parent.parent / "presets.json"

EXIT_OK, EXIT_USAGE, EXIT_LIBRARY, EXIT_VALIDATION, EXIT_EMPTY_STREAM = 0, 1, 2, 3, 4

# Field layout of the published wheel (adrv9002/__init__.py L77-184, v0.3.0).
# Kept static so validation works without the wheel installed.
FIELDS = {
    "rx": [
        "enabled", "adc_high_performance_mode", "frequency_offset_correction_enable",
        "analog_filter_power_mode", "analog_filter_biquad", "analog_filter_bandwidth_hz",
        "channel_bandwidth_hz", "sample_rate_hz", "nco_enable", "nco_frequency_hz", "rf_port",
    ],
    "tx": [
        "enabled", "sample_rate_hz", "frequency_offset_correction_enable",
        "analog_filter_power_mode", "channel_bandwidth_hz", "orx_enabled", "elb_type",
    ],
    "radio": ["ssi_lanes", "ddr", "short_strobe", "lvds", "adc_rate_mode", "fdd", "rx_config", "tx_config"],
    "clk": [
        "device_clock_frequency_khz", "device_clock_output_enable", "device_clock_output_divider",
        "clock_pll_high_performance_enable", "clock_pll_power_mode", "processor_clock_divider",
    ],
}

BOOL_FIELDS = {
    "enabled", "adc_high_performance_mode", "frequency_offset_correction_enable", "analog_filter_biquad",
    "nco_enable", "orx_enabled", "ddr", "short_strobe", "lvds", "fdd",
    "device_clock_output_enable", "clock_pll_high_performance_enable",
}
SIGNED_INT_FIELDS = {"nco_frequency_hz"}

# Library error codes observed with libadrv9002-iio 0.3.0 / API 68.16.2. The
# C reference documents only "a negative errno"; these hints are empirical.
ERRNO_HINTS = {
    135: "observed when adc_rate_mode is 0 — valid values are 1 (low), 2 (medium), 3 (high)",
    138: "observed for lvds=true with ssi_lanes=4 — LVDS allows 1 or 2 lanes, CMOS 1 or 4",
}

_LIB_ORDER = ("libadrv9001-filter-designer", "libadrv9001-stream-gen", "libadrv9001-profile-gen", "libadrv9002-iio")


def load_adrv9002():
    """Import the `adrv9002` wheel module, working around its loader bugs."""
    if "adrv9002" in sys.modules:
        return sys.modules["adrv9002"]
    spec = importlib.util.find_spec("adrv9002")
    if spec is None or not spec.origin:
        raise ImportError(
            "the 'adrv9002' module is not installed in this interpreter "
            f"({sys.executable}); run adrv9002_wheel_install.sh and use its venv's python"
        )
    libs = Path(spec.origin).parent / "libs"
    orig_find = ctypes.util.find_library
    if os.name != "nt" and libs.is_dir():
        for stem in _LIB_ORDER:
            for cand in sorted(libs.iterdir()):
                if cand.name.startswith(stem + ".so") or cand.name.startswith(stem + ".dylib"):
                    ctypes.CDLL(str(cand), mode=ctypes.RTLD_GLOBAL)
                    break
        main = next((p for p in sorted(libs.iterdir()) if p.name.startswith("libadrv9002-iio.")), None)
        if main is not None:
            ctypes.util.find_library = lambda n, _o=orig_find, _m=str(main): _m if n in ("adrv9002-iio", "libadrv9002-iio.dll") else _o(n)
    saved_iio = sys.modules.get("iio")
    stub = types.ModuleType("iio")
    stub._DevicePtr = ctypes.c_void_p  # deliberately no _ContextPtr -> module takes its no-iio path
    sys.modules["iio"] = stub
    try:
        import adrv9002  # noqa: F401
    finally:
        if saved_iio is None:
            sys.modules.pop("iio", None)
        else:
            sys.modules["iio"] = saved_iio
        ctypes.util.find_library = orig_find
    return sys.modules["adrv9002"]


def _is_pow2(n) -> bool:
    return isinstance(n, int) and n > 0 and (n & (n - 1)) == 0


def _check_types(path: str, data: dict, problems: list[str]) -> None:
    """ctypes rejects floats (TypeError) and silently wraps negatives into c_uint32 — catch both here."""
    for k, v in data.items():
        if isinstance(v, (list, dict)):
            continue
        if k in BOOL_FIELDS:
            if not isinstance(v, bool):
                problems.append(f"{path}.{k} must be true/false; got {v!r}")
        elif isinstance(v, bool) or not isinstance(v, int):
            problems.append(f"{path}.{k} must be an integer (no floats: write 30720000, not 30.72e6); got {v!r}")
        elif v < 0 and k not in SIGNED_INT_FIELDS:
            problems.append(f"{path}.{k} must be non-negative; got {v!r}")


def validate_config(cfg: dict) -> list[str]:
    """Return a list of hard problems (empty means the config can be generated)."""
    problems: list[str] = []
    if not isinstance(cfg, dict):
        return ["config must be a JSON object with radio_cfg and clk_cfg"]
    for key in cfg:
        if key not in ("radio_cfg", "clk_cfg"):
            problems.append(f"unknown top-level key {key!r} (expected radio_cfg, clk_cfg)")
    radio = cfg.get("radio_cfg")
    clk = cfg.get("clk_cfg")
    if not isinstance(radio, dict):
        problems.append("radio_cfg must be an object")
        radio = {}
    if not isinstance(clk, dict):
        problems.append("clk_cfg must be an object")
        clk = {}

    for k in radio:
        if k not in FIELDS["radio"]:
            problems.append(f"unknown field radio_cfg.{k}")
    for k in clk:
        if k not in FIELDS["clk"]:
            problems.append(f"unknown field clk_cfg.{k}")
    _check_types("radio_cfg", radio, problems)
    _check_types("clk_cfg", clk, problems)

    chans = {}
    for kind in ("rx", "tx"):
        lst = radio.get(f"{kind}_config", [])
        if not isinstance(lst, list) or len(lst) > 2:
            problems.append(f"radio_cfg.{kind}_config must be a list of at most 2 channel objects")
            lst = []
        for i, ch in enumerate(lst):
            if not isinstance(ch, dict):
                problems.append(f"radio_cfg.{kind}_config[{i}] must be an object")
                continue
            for k in ch:
                if k not in FIELDS[kind]:
                    problems.append(f"unknown field radio_cfg.{kind}_config[{i}].{k}")
            _check_types(f"radio_cfg.{kind}_config[{i}]", ch, problems)
        chans[kind] = lst

    arm = radio.get("adc_rate_mode")
    if arm is not None and arm not in (1, 2, 3):
        problems.append(
            f"radio_cfg.adc_rate_mode must be 1 (low), 2 (medium) or 3 (high); got {arm!r} "
            "(the library rejects 0 with errno 135 even though the Python docs list it)"
        )
    lanes = radio.get("ssi_lanes")
    lvds = radio.get("lvds")
    if lanes is not None and lvds is not None:
        allowed = (1, 2) if lvds else (1, 4)
        if lanes not in allowed:
            problems.append(
                f"radio_cfg.ssi_lanes={lanes!r} is invalid for {'LVDS' if lvds else 'CMOS'}: "
                f"allowed {allowed} (c_ref.html: 1 CMOS/LVDS, 2 LVDS, 4 CMOS)"
            )
    pcd = clk.get("processor_clock_divider")
    if pcd is not None and not (_is_pow2(pcd) and pcd <= 256):
        problems.append(f"clk_cfg.processor_clock_divider must be a power of two in 1..256; got {pcd!r}")

    rx, tx = chans.get("rx", []), chans.get("tx", [])
    for i, t in enumerate(tx):
        if isinstance(t, dict) and t.get("enabled"):
            r = rx[i] if i < len(rx) and isinstance(rx[i], dict) else {}
            if not r.get("enabled"):
                problems.append(
                    f"TX{i + 1} enabled but RX{i + 1} disabled: the driver rejects such a profile "
                    "(the TX SSI clock is derived from RX)"
                )
    return problems


def warnings_for(cfg: dict) -> list[str]:
    """Soft checks worth surfacing; generation proceeds."""
    warns: list[str] = []
    radio = cfg.get("radio_cfg", {}) if isinstance(cfg, dict) else {}
    rx = [c for c in radio.get("rx_config", []) if isinstance(c, dict) and c.get("enabled")]
    tx = [c for c in radio.get("tx_config", []) if isinstance(c, dict) and c.get("enabled")]
    rates = {c.get("sample_rate_hz") for c in rx + tx}
    if len(rates) > 1:
        warns.append(
            f"warning: enabled channels use different sample_rate_hz values {sorted(r for r in rates if r is not None)}; "
            "the ADI reference design derives one SSI clock, so mixed rates usually need a custom HDL — verify on the board"
        )
    return warns


def build_config(mod, cfg: dict):
    """Populate the wheel's ctypes structures from the JSON config by reflection."""
    top = mod.adrv9002_config()

    def fill(struct, data: dict, path: str):
        names = [f[0] for f in struct._fields_]
        for k, v in data.items():
            if k not in names:
                raise ValueError(f"unknown field {path}.{k}")
            if isinstance(v, list):
                arr = getattr(struct, k)
                for i, item in enumerate(v):
                    fill(arr[i], item, f"{path}.{k}[{i}]")
            elif isinstance(v, dict):
                fill(getattr(struct, k), v, f"{path}.{k}")
            else:
                setattr(struct, k, v)

    fill(top.radio_cfg, cfg.get("radio_cfg", {}), "radio_cfg")
    fill(top.clk_cfg, cfg.get("clk_cfg", {}), "clk_cfg")
    return top


@contextlib.contextmanager
def _stdout_to_stderr():
    """The C library prints progress ("Using built-in template files") on fd 1; keep stdout JSON-only."""
    try:
        sys.stdout.flush()
        saved = os.dup(1)
        os.dup2(2, 1)
    except OSError:
        yield
        return
    try:
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text())


def _wheel_info() -> dict | None:
    p = Path(sys.prefix) / "adrv9002-wheel.json"
    if p.is_file():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--config", type=Path, help="config JSON mirroring the adrv9002 Python objects")
    src.add_argument("--preset", help="name from presets.json (see --list-presets)")
    ap.add_argument("--out-dir", type=Path, default=Path("./adrv9002_profiles"))
    ap.add_argument("--name", help="output basename (default: <preset|config stem>_api<API>)")
    ap.add_argument("--api-version", help="driver API version the wheel targets (recorded in meta)")
    ap.add_argument("--allow-empty-stream", action="store_true")
    ap.add_argument("--list-presets", action="store_true")
    ap.add_argument("--self-test", action="store_true", help="import the library and exit")
    args = ap.parse_args(argv)

    if args.list_presets:
        for name, entry in _load_presets().items():
            print(f"{name}: {entry.get('description', '')}")
        return EXIT_OK

    if args.self_test:
        try:
            mod = load_adrv9002()
        except (ImportError, OSError) as e:
            print(f"self-test failed: {e}", file=sys.stderr)
            return EXIT_LIBRARY
        print(json.dumps({"ok": True, "module": getattr(mod, "__file__", None), "iio_enabled": getattr(mod, "iio_enabled", None)}))
        return EXIT_OK

    if args.config is None and args.preset is None:
        ap.error("one of --config or --preset is required")
    if args.preset is not None:
        presets = _load_presets()
        if args.preset not in presets:
            print(f"unknown preset {args.preset!r}; known: {', '.join(presets)}", file=sys.stderr)
            return EXIT_USAGE
        cfg = presets[args.preset]["config"]
        stem = args.preset
    else:
        try:
            cfg = json.loads(args.config.read_text())
        except (OSError, json.JSONDecodeError) as e:
            print(f"cannot read config {args.config}: {e}", file=sys.stderr)
            return EXIT_USAGE
        stem = args.config.stem.removesuffix(".config")

    problems = validate_config(cfg)
    if problems:
        print("config validation failed:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return EXIT_VALIDATION
    for w in warnings_for(cfg):
        print(w, file=sys.stderr)

    wheel = _wheel_info()
    api = args.api_version or (wheel or {}).get("api_version") or "unknown"
    if wheel and args.api_version and wheel.get("api_version") not in (None, args.api_version):
        print(
            f"--api-version {args.api_version} but this venv ({sys.prefix}) was installed for driver API "
            f"{wheel['api_version']} (wheel {wheel.get('wheel_api_version', '?')}); use "
            f"~/.venvs/adrv9002-api{args.api_version}/bin/python or re-run the installer with --api {args.api_version}",
            file=sys.stderr,
        )
        return EXIT_VALIDATION
    name = args.name or f"{stem}_api{api}"

    try:
        mod = load_adrv9002()
    except (ImportError, OSError) as e:
        print(f"cannot load libadrv9002-iio: {e}", file=sys.stderr)
        return EXIT_LIBRARY

    try:
        struct = build_config(mod, cfg)
    except (ValueError, TypeError) as e:
        print(f"config validation failed: {e}", file=sys.stderr)
        return EXIT_VALIDATION

    try:
        with _stdout_to_stderr():
            profile, stream = mod.generate_profile(struct)
    except OSError as e:
        code = e.errno if e.errno is not None else -1
        hint = ERRNO_HINTS.get(code, "library error code (c_ref.html documents only 'a negative errno')")
        print(f"libadrv9002-iio generate_profile failed: errno={code} ({e.strerror}); {hint}", file=sys.stderr)
        return EXIT_LIBRARY

    if not stream and not args.allow_empty_stream:
        print(
            f"generated profile ({len(profile)} bytes) but the stream image is empty; the wheel for "
            f"API {api} may not bundle stream templates — re-download the right wheel, or pass "
            "--allow-empty-stream if you will load a stream from elsewhere",
            file=sys.stderr,
        )
        return EXIT_EMPTY_STREAM

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    profile_path = out / f"{name}.json"
    stream_path = out / f"{name}.stream"
    config_path = out / f"{name}.config.json"
    meta_path = out / f"{name}.meta.json"
    profile_path.write_bytes(profile)
    stream_path.write_bytes(stream)
    config_text = json.dumps(cfg, indent=2) + "\n"
    config_path.write_text(config_text)
    meta = {
        "api_version": api,
        "wheel_api_version": (wheel or {}).get("wheel_api_version", api),
        "library": "libadrv9002-iio 0.3.0 (python 'adrv9002' wheel)",
        "wheel": wheel,
        "preset": args.preset,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "sha256": {"profile": _sha256(profile), "stream": _sha256(stream), "config": _sha256(config_text.encode())},
        "bytes": {"profile": len(profile), "stream": len(stream)},
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps({
        "name": name,
        "api_version": api,
        "profile_path": str(profile_path),
        "stream_path": str(stream_path),
        "config_path": str(config_path),
        "meta_path": str(meta_path),
        "profile_bytes": len(profile),
        "stream_bytes": len(stream),
    }))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
