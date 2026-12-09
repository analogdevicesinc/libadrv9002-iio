# configure-adrv9002 (ADI DataX™)

Sets the runtime parameters a profile does not fix — LO frequencies, gain control mode and
manual gains, TX attenuation, Enable State Machine (ENSM) state, NCO offsets, tracking
calibrations — through the generic pyadi-iio MCP tools on `device_class="adrv9002"`.

## Invoke

the `configure-adrv9002` skill

## What it does

Connects with `connect_device(device_class="adrv9002", uri=...)`, confirms a profile is loaded
(`rx0_sample_rate` readable, `profile` non-empty), checks property names and writability with
`discover_device_capabilities`, then applies the user's settings one `set_property` at a time in
a safe order: control modes before manual values, LOs while the channel is `calibrated`/`primed`,
then gains and tracking enables, and finally `rf_enabled` on the channels that should run. Every
write is read back with `get_property`. Only channels the loaded profile enabled are touched;
the driver answers "No such device" for the others.

## Inputs

Takes the board `ip:` URI, LO, gain, attenuation
and ENSM targets from the user.

## MCP tools called

- `connect_device` (pyadi-iio) — `device_class="adrv9002"`
- `discover_device_capabilities` (pyadi-iio) — confirm property names (`filter_text="lo"`, `"gain"`, `"ensm"`)
- `get_property` / `set_property` (pyadi-iio) — the ADRV9002 property set listed in the
  [skill reference](../../skills/configure-adrv9002/SKILL.md); `set_property` values are JSON-encoded strings

## Outputs

Reports per-channel LO/gain/ENSM before/after values with the readback of
every property set. No file is written.

## Prerequisites

A profile already loaded on the board ([load-adrv9002-profile](load-adrv9002-profile.md)) and the
pyadi-iio MCP server configured. Sample rate, bandwidth and interface cannot be changed here;
regenerate and reload a profile for those.

See the full agent instructions: [skills/configure-adrv9002/SKILL.md](https://github.com/analogdevicesinc/libadrv9002-iio/blob/main/skills/configure-adrv9002/SKILL.md)
