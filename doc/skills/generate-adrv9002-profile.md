# generate-adrv9002-profile (ADI DataX™)

Generates the profile JSON and stream binary that the Linux `adrv9002` driver needs, from
radio parameters, using ADI's `libadrv9002-iio` Python binding — the scripted equivalent of
the TES "Generate Profile File" button.

## Invoke

the `generate-adrv9002-profile` skill

## What it does

ADRV9002-family parts (ADRV9002/3/4/5 on AD-JUPITER-EBZ, ZCU102, ZC706, ZedBoard) are
configured by loading a profile and a stream image into the driver; both are specific to the
ADRV9001 API version the driver was built with. This skill first pins that API version (from
the user, from a reachable board's `api_version` debug attribute via the
pyadi-iio MCP, or by asking), then makes sure the matching `adrv9002` wheel is installed in
`~/.venvs/adrv9002-api<API>`. The wheel is not on PyPI and sits behind ADI's library license,
so the skill shows the exact download URL and asks the user one explicit yes/no question
before running its bundled installer with `--accept-license`; it never fetches the wheel
otherwise. It then builds a configuration — from one of six bundled presets (LTE 1.4/5/10/20/40
MHz, LVDS or CMOS) or a user-written config JSON that mirrors the library's Python objects —
validates it against the library's and driver's documented constraints, and runs
`adrv9002.generate_profile` through a bundled script that writes the profile, the stream, a
copy of the config and a metadata file with hashes and the API version.

The skill is a standalone building block: ADRV9002 uses an SSI (LVDS/CMOS) interface, not JESD204.

## Inputs

Takes the board `ip:` URI and API version from the user.
Prompts the user for the API version if no board provides it, for
license acceptance if the wheel is missing, and for the radio parameters (preset or
per-channel sample rate, bandwidth, NCO, interface, duplex mode, device clock).

## Tools called

- `scripts/adrv9002_wheel_install.sh` — builds the documented `packages.analog.com` wheel URL
  for the API version and host platform, downloads after consent, installs with `--no-deps`
  into a per-API venv, records `adrv9002-wheel.json`, and self-tests the import
- `scripts/adrv9002_profile_gen.py` — validates the config, works around the published
  wheel's loader bugs, calls `adrv9002.generate_profile`, writes the four output files
- `connect_device` / `get_property` (pyadi-iio MCP) — optional board readback of
  `api_version` and `profile` (`SSI interface`, `Device clk(Hz)`)

```{note}
Every published libadrv9002-iio 0.3.0 package is built without libiio, so the binding's
`generate_load_profile_iio` cannot be used; the unit test `test_tool_names.py` rejects any
skill that calls it. Loading is a separate step — see
[load-adrv9002-profile](load-adrv9002-profile.md).
```

## Outputs

Under `./adrv9002_profiles/`: `<name>.json`, `<name>.stream`, `<name>.config.json`,
`<name>.meta.json`, with `<name>` defaulting to `<preset>_api<API>`.
The API version and venv are reported to the user; `.meta.json` is the record.

## Prerequisites

Python 3.10–3.12 on x86_64 (Ubuntu 22.04/24.04 wheels) or 3.11 on arm64/armv7; `curl`;
network access to `packages.analog.com` or a manually downloaded wheel passed with
`--wheel`. No board is required.

See the full agent instructions: [skills/generate-adrv9002-profile/SKILL.md](https://github.com/analogdevicesinc/libadrv9002-iio/blob/main/skills/generate-adrv9002-profile/SKILL.md)
