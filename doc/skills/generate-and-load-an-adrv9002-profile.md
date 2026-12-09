# Generate and load an ADRV9002 profile (ADI DataX™)

Bring an AD-JUPITER-EBZ (or any ADRV9002/3/4/5 board running ADI's Linux image) to a known
sample rate without the Windows TES GUI: generate a profile with `libadrv9002-iio`, load it,
set the LO, capture. Three skills, run in order.

## 1. Find the driver API version

With the board booted and reachable (Jupiter: `iio_info -s` shows it as `ip:<addr>`), start
the `generate-adrv9002-profile` skill and give it the URI. The skill reads `api_version`
and the current `profile` (`SSI interface`, `Device clk(Hz)`) through the pyadi-iio MCP and
notes the version. Without a board, tell the skill the version from the boot log
(`adrv9002 ... API version`) or accept its `68.16.2` default.

## 2. Install the wheel once per API version

If `~/.venvs/adrv9002-api<API>` does not exist, the skill shows the wheel URL and asks whether
you accept ADI's library license. Say yes and it runs:

```bash
bash <skill-dir>/scripts/adrv9002_wheel_install.sh --api 68.16.2 --accept-license
```

Two boards on different driver releases get two venvs; nothing is installed system-wide.

## 3. Pick a preset or describe the radio

`lte_20_lvds2` (30.72 MSPS, 18 MHz, LVDS 2-lane DDR, TDD, 38.4 MHz device clock) is the
documented reference and matches the shipped Jupiter/ZCU102 bitstreams. For something else,
start from a preset's `.config.json`, edit, and the skill validates it before generating.
Outputs land in `./adrv9002_profiles/` with the API version in the file name.

## 4. Load it

The `load-adrv9002-profile` skill writes `stream_config` then `profile_config` on
`adrv9002-phy` and prints the readback; `rx0_sample_rate` should equal the config's rate and
`ssi_interface` must say `LVDS` on an LVDS bitstream. A version mismatch stops the load before
anything is written.

## 5. Set LO and gain, then capture

The `configure-adrv9002` skill sets `rx0_lo`/`tx0_lo`, gain mode and manual gain, and moves
the channels to `rf_enabled`. Then capture RX data through the same pyadi-iio connection (`device_class="adrv9002"`;
see the `configure-adrv9002` skill) — there are no JESD204 NCO/test-tone steps; use
an RF cable TX→RX for a loopback.

## When something is off

- **Wrong API** — regenerate; profiles carry no version field, which is why the skills pin it
  in the file names and `.meta.json`.
- **Interface mismatch** — the profile's `lvds`/`ssi_lanes` must match the bitstream; the board
  readback in step 1 tells you what the running design expects.
- **TX without RX** — the driver rejects a profile that enables TX*n* with RX*n* disabled.
