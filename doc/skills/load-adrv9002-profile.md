# load-adrv9002-profile (ADI DataX™)

Loads a profile JSON and stream binary into the running `adrv9002` driver on a board over
libiio, in the order the driver requires, and reads back what it accepted.

## Invoke

the `load-adrv9002-profile` skill

## What it does

The driver exposes two write-only attributes on the `adrv9002-phy` IIO device:
`stream_config` (binary) and `profile_config` (text). The stream must be written first; the new
stream only takes effect with the profile loaded after it. The skill runs a bundled script with
the host's `pylibiio` that opens the `ip:` context with a 30-second timeout, reads the driver's
`api_version` debug attribute and refuses to continue if it differs from the profile's API
version (unless the user explicitly forces it), writes the stream with
`iio_device_attr_write_raw` — the binary contains NUL bytes, and pyadi-iio's own `write_stream`
truncates at the first one — then writes the profile and prints the readback: `SSI interface`,
`Device clk(Hz)`, `Duplex Mode` from `profile_config`, plus RX1's sample rate and bandwidth.
The skill compares that readback with the config the profile was generated from.

A documented fallback copies both files to the board and `cat`s them into sysfs over SSH or a
serial/labgrid shell when the host has no `pylibiio` or no network route.

## Inputs

Takes the profile and stream paths, their API version (from `.meta.json`) and the board
`ip:` URI from the user.

## Tools called

- `scripts/adrv9002_profile_load.py` — the libiio load + readback
- `connect_device` / `get_property` (pyadi-iio MCP) — optional cross-check of `profile` and
  `rx0_sample_rate` after loading
- a shell-on-the-board tool (e.g. a labgrid MCP `run_shell_command`) — only in the on-board fallback

## Outputs

Prints a JSON readback (`api_version`, `ssi_interface`, `device_clk_hz`, `duplex_mode`,
`rx0_sample_rate`, `rx0_rf_bandwidth`); no file is written.

## Prerequisites

A booted board running `iiod` reachable over `ip:` (AD-JUPITER-EBZ, or a Kuiper-booted
ZCU102/ZC706/ZedBoard), `pylibiio` 0.x on the host, and a profile + stream generated for the
board's API version by [generate-adrv9002-profile](generate-adrv9002-profile.md).

See the full agent instructions: [skills/load-adrv9002-profile/SKILL.md](https://github.com/analogdevicesinc/libadrv9002-iio/blob/main/skills/load-adrv9002-profile/SKILL.md)
