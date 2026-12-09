---
name: configure-adrv9002
description: Set ADRV9002-family runtime parameters (LO, gain mode and gain, ENSM, TX attenuation, NCO, tracking calibrations) through the pyadi-iio MCP after a profile is loaded
---

# Configure ADRV9002 (ADI DataX™)

Use the published pyadi-iio MCP server's generic tools (`connect_device`, `get_property`,
`set_property`, `discover_device_capabilities`) with `device_class="adrv9002"` to set the
things a profile does not fix: LO frequencies, gain control mode and manual gains, TX
attenuation, the Enable State Machine (ENSM) per channel, NCO offsets and tracking
calibrations. Everything here is an ordinary property of pyadi-iio's `adi.adrv9002` class
([`adi/adrv9002.py`](https://github.com/analogdevicesinc/pyadi-iio/blob/main/adi/adrv9002.py))
reached through `get_property`/`set_property`; there is no ADRV9002-specific MCP tool.

Sample rate, bandwidth and interface are **read-only here** — they come from the loaded
profile. If `rx0_sample_rate` is unreadable or `profile` is empty, stop and send the user to
the `load-adrv9002-profile` skill first.

Prerequisites: a board running the Linux `adrv9002` driver and reachable over libiio (`ip:` URI),
and the [pyadi-iio](https://github.com/analogdevicesinc/pyadi-iio) MCP server registered with
Claude Code.

## Workflow

1. Take the board's `ip:` URI from the user. If the user has the profile's `<name>.config.json`
   or `<name>.meta.json` from `generate-adrv9002-profile`, ask for its path (it says which
   channels the profile enabled and which API version it targets).
2. `connect_device(device_class="adrv9002", uri=...)`; connecting takes a few seconds (the class
   sets a 30 s IIO timeout). Read `profile`, `rx0_sample_rate`, `rx0_rf_bandwidth` as the sanity
   check that a profile is present — an unreadable `rx0_sample_rate` is a stop condition. Also
   read `api_version` and compare with the profile's API version when the user gave you its
   `.meta.json`; an unreadable `api_version` (debugfs needs root `iiod`) is only a warning here.
   Which channels the profile enabled: from the `.config.json` when you have it, otherwise a
   channel is enabled iff `rx{n}_sample_rate` / `tx{n}_sample_rate` reads without
   "No such device".
3. Before writing, `discover_device_capabilities(connection_id, filter_text="lo")` (or `"gain"`,
   `"ensm"`) to confirm the property names and that they are writable on this device/profile.
4. Apply the user's settings with one `set_property` per property, in this order:
   1. read `rx_ensm_mode_chan*` / `tx_ensm_mode_chan*` so you can report the before/after state
      (after a profile load the channels are usually already `rf_enabled`; the driver moves the
      channel through the required states on an LO write itself — do not force `calibrated` first);
   2. gain/attenuation **modes** (`gain_control_mode_chan*`, `atten_control_mode_chan*`,
      `digital_gain_control_mode_chan*`) before any manual gain value;
   3. LOs (`rx*_lo`, `tx*_lo`) and NCOs;
   4. manual gains (`rx_hardwaregain_chan*`, `tx_hardwaregain_chan*`, `interface_gain_chan*`);
   5. tracking enables;
   6. finally ENSM to `rf_enabled` on the channels that should run (and `calibrated` on any the
      user wants idle).
   Only touch channels the profile enabled — attributes of disabled channels return "No such device".
5. Read every value back with `get_property` and report the result (see Outputs).

## MCP Tool Calls

`value` is a **JSON-encoded string**: integers as `"2400000000"`, strings quoted as
`'"rf_enabled"'`, booleans as `"true"`.

```
connect_device(device_class="adrv9002", uri="ip:<board-ip>")
get_property(connection_id="<id>", property_name="api_version")
get_property(connection_id="<id>", property_name="profile")
get_property(connection_id="<id>", property_name="rx0_sample_rate")
discover_device_capabilities(connection_id="<id>", filter_text="lo")

set_property(connection_id="<id>", property_name="gain_control_mode_chan0", value='"spi"')
set_property(connection_id="<id>", property_name="rx0_lo", value="2400000000")
set_property(connection_id="<id>", property_name="tx0_lo", value="2400000000")
set_property(connection_id="<id>", property_name="rx_hardwaregain_chan0", value="20")
set_property(connection_id="<id>", property_name="tx_hardwaregain_chan0", value="-10")
set_property(connection_id="<id>", property_name="rx_ensm_mode_chan0", value='"rf_enabled"')
set_property(connection_id="<id>", property_name="tx_ensm_mode_chan0", value='"rf_enabled"')
get_property(connection_id="<id>", property_name="rx0_lo")
```

## Property reference

Verified against `adi/adrv9002.py` (chan0 = RX1/TX1, chan1 = RX2/TX2; `rx0`/`tx0` likewise).
Allowed strings come from the driver's `*_available` attributes; read them with
`discover_device_capabilities` or on the board if unsure.

| Property | Role | Values |
|---|---|---|
| `rx0_lo`, `rx1_lo`, `tx0_lo`, `tx1_lo` | LO frequency, Hz | int, 30 MHz – 6 GHz |
| `rx_ensm_mode_chan{0,1}`, `tx_ensm_mode_chan{0,1}` | Enable State Machine per channel | `"calibrated"`, `"primed"`, `"rf_enabled"` |
| `gain_control_mode_chan{0,1}` | RX gain control | e.g. `"spi"` (manual), `"pin"`, `"automatic"` — check `*_available` |
| `rx_hardwaregain_chan{0,1}` | RX manual gain, dB (manual mode) | float |
| `tx_hardwaregain_chan{0,1}` | TX attenuation, dB (negative) | float, e.g. `-10` |
| `atten_control_mode_chan{0,1}` | TX attenuation control | e.g. `"bypass"`, `"spi"`, `"pin"` |
| `interface_gain_chan{0,1}`, `digital_gain_control_mode_chan{0,1}` | RX digital/interface gain | per `*_available` |
| `rx{0,1}_nco_frequency`, `tx{0,1}_nco_frequency` | NCO offset, Hz | int |
| `rx{0,1}_en`, `tx{0,1}_en`, `rx{0,1}_port_en`, `tx{0,1}_port_en` | channel / port enables | bool |
| `*_tracking_en_chan{0,1}` (`agc`, `bbdc_rejection`, `hd`, `quadrature_fic`, `quadrature_w_poly`, `rfdc`, `rssi` for RX; `close_loop_gain`, `lo_leakage`, `loopback_delay`, `pa_correction`, `quadrature` for TX) | tracking calibrations | bool |
| `rx{0,1}_sample_rate`, `rx{0,1}_rf_bandwidth`, `tx{0,1}_sample_rate`, `tx{0,1}_rf_bandwidth` | from the profile | read-only |
| `profile` | parsed `profile_config` readback (`SSI interface`, `Device clk(Hz)`, `Duplex Mode` …) | read-only dict |
| `api_version` | driver API version (debug attribute) | read-only string |
| `rx_dma_mode`, `tx_dma_mode` | DMA split/combined mode | read-only |

Loading a profile is **not** done here (`stream`/`profile` setters exist on the class but the
`stream` path truncates binaries) — use the `load-adrv9002-profile` skill.

## Capturing data afterwards

The same pyadi-iio MCP connection (`device_class="adrv9002"`) can capture RX samples. This is an
SSI device, not JESD204: there are no `*_nco_frequencies` / `*_test_tone_en` properties and no
JESD status check. Before `capture_rx_data`, `set_property(connection_id, "rx_enabled_channels",
"[0]")` (or `"[0, 1]"`) to match the channels the profile enabled, and read the sample rate from
`rx0_sample_rate` (`rx_sample_rate` does not exist on this class). For a loopback tone use an RF
cable TX→RX plus a DDS on the FPGA (`configure_dds`) or an external source.

## Outputs

Report to the user, per channel you touched (`rx0`, `rx1`, `tx0`, `tx1`; omit the others), the
before/after value of each property and its readback, e.g.:

```
rx0: lo 2400000000 Hz, gain_control_mode spi, hardwaregain 20 dB, ensm calibrated -> rf_enabled
tx0: lo 2400000000 Hz, atten_control_mode bypass, hardwaregain -10 dB, ensm calibrated -> rf_enabled
```

No file is written.

## Success Criteria

- `connect_device` returned a `connection_id` and `rx0_sample_rate` was readable (a profile is loaded)
- Every `set_property` was followed by a `get_property` readback that matches the requested value
- Channels not enabled by the profile were not touched
- The report lists every channel touched with its readbacks
