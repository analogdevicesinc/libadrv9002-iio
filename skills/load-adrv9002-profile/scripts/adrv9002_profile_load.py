#!/usr/bin/env python3
"""Load an ADRV9002-family stream + profile onto a board over libiio and read back.

    adrv9002_profile_load.py --uri ip:10.0.0.146 --stream p.stream --profile p.json --expect-api 68.16.2

Order is fixed by the driver (linux/docs/drivers/iio-transceiver/adrv9002.rst):
stream_config (binary) first, then profile_config (text). The stream is
written with iio_device_attr_write_raw because the binary contains NUL bytes
and pyadi-iio's write_stream (c_char_p) would truncate it at the first one.

Needs the host's pylibiio (0.x bindings, `import iio`), not the generation venv.
stdout: one JSON line with the readback. Exit codes: 0 ok, 1 usage, 2 IIO/device
error, 3 API version mismatch (override with --force).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
from pathlib import Path

EXIT_OK, EXIT_USAGE, EXIT_IIO, EXIT_API_MISMATCH = 0, 1, 2, 3

PROFILE_READBACK_KEYS = {
    "SSI interface": ("ssi_interface", str),
    "Device clk(Hz)": ("device_clk_hz", int),
    "Duplex Mode": ("duplex_mode", str),
}


def parse_profile_readback(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if key in PROFILE_READBACK_KEYS:
            name, conv = PROFILE_READBACK_KEYS[key]
            try:
                out[name] = conv(value)
            except ValueError:
                out[name] = value
    return out


def _write_raw(iio, dev, attr: str, data: bytes) -> None:
    fn = iio._lib.iio_device_attr_write_raw
    try:
        fn.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
        fn.restype = ctypes.c_ssize_t
    except AttributeError:  # test stubs are plain callables
        pass
    n = fn(dev._device, attr.encode(), data, len(data))
    if n is not None and n < 0:
        raise OSError(-n, f"iio_device_attr_write_raw({attr}) failed")


def _chan_attr(dev, chan: str, attr: str, is_output: bool = False):
    ch = dev.find_channel(chan, is_output)
    if ch is None or attr not in ch.attrs:
        return None
    try:
        return int(ch.attrs[attr].value)
    except (ValueError, TypeError):
        return ch.attrs[attr].value


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--uri", required=True, help="libiio context URI, e.g. ip:10.0.0.146")
    ap.add_argument("--stream", required=True, type=Path)
    ap.add_argument("--profile", required=True, type=Path)
    ap.add_argument("--expect-api", help="driver API version the profile was generated for")
    ap.add_argument("--force", action="store_true", help="load even if api_version differs")
    ap.add_argument("--device", default="adrv9002-phy")
    ap.add_argument("--timeout-ms", type=int, default=30000, help="pyadi-iio uses 30 s for profile loads")
    args = ap.parse_args(argv)

    try:
        stream = args.stream.read_bytes()
        profile = args.profile.read_text()
    except OSError as e:
        print(f"cannot read input: {e}", file=sys.stderr)
        return EXIT_USAGE
    if not stream:
        print(f"{args.stream} is empty; refusing to load an empty stream", file=sys.stderr)
        return EXIT_USAGE

    try:
        import iio
    except ImportError:
        print("pylibiio is not importable in this interpreter; pip install 'pylibiio<1' or use the sysfs fallback", file=sys.stderr)
        return EXIT_IIO
    if not hasattr(getattr(iio, "_lib", None), "iio_device_attr_write_raw"):
        print("this 'iio' module is not the pylibiio 0.x binding (no iio_device_attr_write_raw); "
              "install pylibiio<1 against libiio 0.x, or use the sysfs fallback", file=sys.stderr)
        return EXIT_IIO

    try:
        ctx = iio.Context(args.uri)
    except OSError as e:
        print(f"cannot open IIO context {args.uri}: {e}", file=sys.stderr)
        return EXIT_IIO
    ctx.set_timeout(args.timeout_ms)
    dev = ctx.find_device(args.device)
    if dev is None:
        names = [getattr(d, "name", "?") for d in ctx.devices]
        print(f"device {args.device!r} not found at {args.uri}; devices present: {names}", file=sys.stderr)
        return EXIT_IIO

    api = None
    try:
        api = dev.debug_attrs["api_version"].value.strip()
    except (KeyError, OSError, AttributeError):
        print("warning: could not read debug attr api_version (debugfs not mounted or not root on iiod?)", file=sys.stderr)
    if args.expect_api:
        if api is None:
            msg = (f"cannot verify the board's API version against profile API {args.expect_api}; "
                   "read it on the board (cat /sys/kernel/debug/iio/iio:device*/api_version, or the "
                   "'adrv9002' line in dmesg) and pass --force only if it matches")
            if not args.force:
                print(msg, file=sys.stderr)
                return EXIT_API_MISMATCH
            print(f"warning: {msg}; continuing because --force", file=sys.stderr)
        elif api != args.expect_api:
            msg = f"driver api_version {api} != profile API {args.expect_api}; profiles are API-specific"
            if not args.force:
                print(f"{msg} — regenerate with the matching wheel, or pass --force", file=sys.stderr)
                return EXIT_API_MISMATCH
            print(f"warning: {msg}; continuing because --force", file=sys.stderr)

    try:
        _write_raw(iio, dev, "stream_config", stream)
        dev.attrs["profile_config"].value = profile
    except OSError as e:
        print(f"profile load failed: {e} (the driver prints the detailed reason in dmesg on the board)", file=sys.stderr)
        return EXIT_IIO

    readback = {"api_version": api, "uri": args.uri, "device": args.device,
                "stream_bytes": len(stream), "profile_bytes": len(profile)}
    try:
        readback.update(parse_profile_readback(dev.attrs["profile_config"].value))
    except (KeyError, OSError) as e:
        print(f"warning: profile_config readback failed: {e}", file=sys.stderr)
    readback["rx0_sample_rate"] = _chan_attr(dev, "voltage0", "sampling_frequency")
    readback["rx0_rf_bandwidth"] = _chan_attr(dev, "voltage0", "rf_bandwidth")
    print(json.dumps(readback))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
