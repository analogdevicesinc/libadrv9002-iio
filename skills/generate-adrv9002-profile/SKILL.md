---
name: generate-adrv9002-profile
description: Generate an ADRV9002/3/4/5 profile JSON and stream binary with libadrv9002-iio's Python binding, replacing the TES GUI step
---

# Generate ADRV9002 Profile (ADI DataX™)

Use ADI's [libadrv9002-iio](https://analogdevicesinc.github.io/libadrv9002-iio/library-public/)
Python binding (`import adrv9002`) to turn radio parameters — sample rate, bandwidth, SSI
interface, device clock — into the two files the Linux `adrv9002` driver needs: a **profile
JSON** and a **stream binary**. This is what the Windows-only Transceiver Evaluation Software
(TES) "Generate Profile File" button does, scripted.

ADRV9002-family parts (ADRV9002/3/4/5 on AD-JUPITER-EBZ, ZCU102, ZC706, ZedBoard) use an SSI
(LVDS/CMOS) interface, **not JESD204**. Pushing the result to a board is the
`load-adrv9002-profile` skill; runtime settings afterwards are `configure-adrv9002`.

Context: these skills live in the
[libadrv9002-iio](https://github.com/analogdevicesinc/libadrv9002-iio) repo, which hosts the
library's [documentation and examples](https://analogdevicesinc.github.io/libadrv9002-iio/). The
library itself is a prebuilt, proprietary-licensed wheel (step 2), not source in this repo.

Bundled with this skill (`<skill-dir>` is the directory holding this SKILL.md; always invoke
the scripts through their interpreter, never by bare path):

- `scripts/adrv9002_wheel_install.sh` — consent-gated wheel download into `~/.venvs/adrv9002-api<API>`
- `scripts/adrv9002_profile_gen.py` — config JSON → `<name>.json` + `<name>.stream` (+ config copy + meta)
- `presets.json` — known-good configurations (`--list-presets`)

## Workflow

1. **Pin the driver API version first.** Profiles are specific to the ADRV9001 API version the
   driver was built with and carry no version field themselves, so a wrong-API profile is the
   most common failure. Resolve it in this order and never silently assume:
   - an API version the user already gave you (or an existing `<name>.meta.json` they point to);
   - a reachable board (a user-supplied `ip:` URI): read it through the pyadi-iio
     MCP (see Commands) — `api_version` is the exact string the wheel must match, and `profile`
     reveals the current `SSI interface` and `Device clk(Hz)` the bitstream expects;
   - otherwise ask the user. Supported driver API versions: `68.10.1`, `68.13.7`, `68.14.10`,
     `68.16.2`, `68.20.12`; `68.16.2` is the default suggestion.

   **Always use the board's version string, unchanged, everywhere**: `--api <board API>` to the
   installer, `--api-version <board API>` to the generator, and `~/.venvs/adrv9002-api<board API>` as the venv. The installer maps 68.13.7 and
   68.14.10 to the published 68.16.2 wheel internally and records both values; the loader compares
   the board's string against `api_version`, so never substitute the wheel's version yourself.
   The generator refuses (exit 3) an `--api-version` that differs from the venv's own record.
2. **Ensure the wheel.** Run the self-test (Commands). If it fails, the library is not installed
   for that API. The `adrv9002` wheel is **not on PyPI**: it ships under ADI's proprietary
   library license ([LICENSE_library.pdf](https://github.com/analogdevicesinc/libadrv9002-iio/blob/main/LICENSE_library.pdf))
   behind an "I agree" checkbox on the
   [Downloads page](https://analogdevicesinc.github.io/libadrv9002-iio/library-public/downloads.html).
   Run the installer with `--dry-run` to show the exact wheel URL and venv path, then ask the
   user **one explicit yes/no question**: "Do you accept ADI's libadrv9002-iio library license so
   I can download this wheel?" Only on a yes run the installer with `--accept-license`. On a no,
   stop and give the manual route: download the wheel from the Downloads page and pass it with
   `--wheel <path>`. Do not fetch the wheel any other way.
3. **Choose the configuration.** Start from a preset (`--list-presets`, table below) or write a
   config JSON whose keys mirror the Python objects (`radio_cfg.rx_config[0].sample_rate_hz` …,
   reference below). If the user named a preset or supplied a config, use it as given; otherwise
   gather: per channel `enabled`, `sample_rate_hz`, `channel_bandwidth_hz`,
   `nco_enable`/`nco_frequency_hz`, `rf_port`; radio `lvds`, `ssi_lanes`, `ddr`, `short_strobe`,
   `fdd`, `adc_rate_mode`; clock `device_clock_frequency_khz`. Ask only about the interface and
   device clock when no board readback was possible and the user did not say. ADI eval
   boards and Jupiter use a 38.4 MHz device clock and the ADI reference HDL is built for one
   interface (LVDS 2-lane DDR on the shipped Jupiter/ZCU102 images) — the interface in the
   profile must match the bitstream, which is why the board readback in step 1 matters.
4. **Validate, then generate.** The script refuses (exit 3) the combinations the library or
   driver reject: `adc_rate_mode` outside 1–3, LVDS with 4 lanes or CMOS with 2, a
   non-power-of-two `processor_clock_divider`, a TX channel enabled without its RX, unknown
   field names, floats or negative values in integer fields (write `30720000`, not `30.72e6`),
   non-boolean flags. It warns (stderr) when enabled channels use different sample rates. Run it
   with the venv's interpreter; stdout is one JSON line with the four output paths.
5. **Report and hand off.** Tell the user the four output paths, the API version and the venv you
   used, and that the next step is the `load-adrv9002-profile` skill (give it the `.json`,
   `.stream` and API version).

## Commands

Board readback through the pyadi-iio MCP (only when a board is up; skip otherwise):

```
connect_device(device_class="adrv9002", uri="ip:<board-ip>")
get_property(connection_id="<id>", property_name="api_version")
get_property(connection_id="<id>", property_name="profile")
```

`profile` returns the driver's `profile_config` readback (a dict of `key: value` lines in current
pyadi-iio, raw text in older releases) — look for `SSI interface` (e.g. `LVDS`), `Device clk(Hz)`
(e.g. `38400000`) and `Duplex Mode`.

Shell (replace `<skill-dir>` with this skill's directory):

```bash
API=68.16.2
VENV=~/.venvs/adrv9002-api$API
"$VENV/bin/python" <skill-dir>/scripts/adrv9002_profile_gen.py --self-test            # is the wheel usable?
bash <skill-dir>/scripts/adrv9002_wheel_install.sh --api $API --dry-run                # show URL + venv, no network
bash <skill-dir>/scripts/adrv9002_wheel_install.sh --api $API --accept-license         # ONLY after the user said yes
"$VENV/bin/python" <skill-dir>/scripts/adrv9002_profile_gen.py --list-presets
"$VENV/bin/python" <skill-dir>/scripts/adrv9002_profile_gen.py --preset lte_20_lvds2 --api-version $API --out-dir ./adrv9002_profiles
"$VENV/bin/python" <skill-dir>/scripts/adrv9002_profile_gen.py --config ./adrv9002_profiles/my.config.json --api-version $API --out-dir ./adrv9002_profiles --name my
```

The installer auto-detects the wheel for the host (x86_64 + Python 3.12 → Ubuntu 24.04 wheel,
x86_64 + 3.10 → Ubuntu 22.04, aarch64 + 3.11 → arm64, armv7l + 3.11 → armv7); pass
`--python <interpreter>` or `--os` when the host's default Python has no matching wheel. It
installs with `--no-deps` and the generator preloads the bundled shared libraries itself — the
published wheel's own loader is broken in both directions (its `pylibiio` dependency pulls
bindings that need libiio 1.x, and with or without them the module fails to import); do not
"fix" this by `pip install pylibiio` into that venv.

## Presets

| Preset | Rate / BW | Interface | Source |
|---|---|---|---|
| `lte_20_lvds2` | 30.72 MSPS / 18 MHz | LVDS 2-lane DDR | the documented reference config (`examples.html`, "same as ref_profile.json") |
| `lte_40_lvds2` | 61.44 MSPS / 38 MHz | LVDS 2-lane DDR | rates from pyadi-iio `examples/adrv9002_profiles/lte_40_lvds_*.json` (TES) |
| `lte_10_lvds2` | 15.36 MSPS / 9 MHz | LVDS 2-lane DDR | rates from pyadi-iio `lte_10_lvds_nco_*.json` (TES), NCO off |
| `lte_5_lvds2` | 7.68 MSPS / 4.5 MHz | LVDS 2-lane DDR | rates from pyadi-iio `lte_5_cmos_*.json` (TES), interface switched to LVDS |
| `lte_5_cmos4` | 7.68 MSPS / 4.5 MHz | CMOS 4-lane SDR | pyadi-iio `lte_5_cmos_*.json` (TES) |
| `lte_1p4_lvds2` | 1.92 MSPS / 1.08 MHz | LVDS 2-lane DDR | standard LTE 1.4 MHz numbers; not from a TES file |

All six are TDD (`fdd: false`), both RX and TX enabled, `adc_rate_mode: 3`, 38.4 MHz device
clock, and were generated successfully with libadrv9002-iio 0.3.0 for API 68.16.2
(63 KB profile, 32768-byte stream each). A preset is a starting point: copy its
`<name>.config.json`, edit, and pass `--config`.

## Config reference

Exact field names of the wheel's objects (`adrv9002/__init__.py`); values per the C reference.

| Field | Values |
|---|---|
| `radio_cfg.lvds` | `true` LVDS, `false` CMOS |
| `radio_cfg.ssi_lanes` | `1` (CMOS or LVDS), `2` (LVDS only), `4` (CMOS only) |
| `radio_cfg.ddr`, `short_strobe`, `fdd` | booleans; `false` = SDR / long strobe / TDD |
| `radio_cfg.adc_rate_mode` | `1` low, `2` medium, `3` high — the Python docs' `0` is rejected by the library (errno 135) |
| `radio_cfg.rx_config[i]` | `enabled`, `adc_high_performance_mode`, `frequency_offset_correction_enable`, `analog_filter_power_mode` (0/1/2), `analog_filter_biquad`, `analog_filter_bandwidth_hz`, `channel_bandwidth_hz`, `sample_rate_hz`, `nco_enable`, `nco_frequency_hz` (signed), `rf_port` (0 = RX-A, 1 = RX-B) |
| `radio_cfg.tx_config[i]` | `enabled`, `sample_rate_hz`, `frequency_offset_correction_enable`, `analog_filter_power_mode`, `channel_bandwidth_hz`, `orx_enabled`, `elb_type` (0 off, 1 before PA, 2 after PA) |
| `clk_cfg` | `device_clock_frequency_khz`, `device_clock_output_enable`, `device_clock_output_divider`, `clock_pll_high_performance_enable`, `clock_pll_power_mode` (0/1/2), `processor_clock_divider` (1, 2, 4 … 256) |

Driver-side rules the script enforces: TX*n* requires RX*n* (the TX SSI clock is derived from
RX); in rx2tx2 (MIMO) device-tree mode RX1 cannot be disabled.

## Error table

| Symptom | Meaning / fix |
|---|---|
| `No such file or directory` on `$VENV/bin/python` | No venv for that API yet — `--dry-run`, ask for consent, then run the installer with `--api <API>` |
| `self-test failed: the 'adrv9002' module is not installed` | Wrong interpreter or a half-installed venv — re-run the installer (after consent) for `--api <API>` |
| `--api-version X but this venv ... was installed for driver API Y` (exit 3) | Use `~/.venvs/adrv9002-api<X>` (install it if missing); never stamp a profile with an API its wheel does not target |
| installer: `could not create venv` / `curl is required` | `apt install python3-venv` (or `--python <interpreter>`), `apt install curl` |
| installer: `no published wheel for <arch> with Python <ver>` | Only cp312 (Ubuntu 24.04), cp310 (22.04), cp311 (arm64/armv7) wheels exist; pass `--python` for a matching interpreter |
| installer: `download failed` | URL gated or offline — have the user download from the Downloads page and rerun with `--wheel <file>` |
| `config validation failed:` (exit 3) | Fix the listed field; the message names the rule and its source |
| `generate_profile failed: errno=135` | Observed for `adc_rate_mode: 0`; use 1–3 |
| `generate_profile failed: errno=138` | Observed for LVDS with `ssi_lanes: 4`; LVDS allows 1 or 2 |
| other `errno=1xx` | A library/profile-generator code; the C reference documents only "a negative errno". Report the number with the config to the user |
| `stream image is empty` (exit 4) | Wheel without stream templates for that API — re-download the right wheel; `--allow-empty-stream` only if a stream will come from elsewhere |

## Outputs

Under `./adrv9002_profiles/` (default `--out-dir`): `<name>.json` (profile), `<name>.stream`
(binary), `<name>.config.json` (the input, for reproducibility), `<name>.meta.json` (board API
version and the wheel's own API version, wheel URL + sha256, output sha256s, timestamp). Default `<name>` is
`<preset-or-config-stem>_api<API>` so files self-describe their API version.

No other state file is written; the `.meta.json` is the record.

## Success Criteria

- The API version came from the config, the board, or the user — not assumed
- The wheel was installed only after the user's explicit license acceptance in this session (or was already present)
- The script exited 0; `<name>.json` parses as JSON and `<name>.stream` is non-empty (32768 bytes with 0.3.0)
- The user was given the profile, stream, config and meta paths and the API version they target
