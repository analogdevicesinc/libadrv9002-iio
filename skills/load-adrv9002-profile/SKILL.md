---
name: load-adrv9002-profile
description: Load a generated ADRV9002-family profile and stream onto a board over libiio (stream_config then profile_config) and verify the readback
---

# Load ADRV9002 Profile (ADI DataX™)

Push a profile JSON + stream binary (from the `generate-adrv9002-profile` skill, or from
TES) into the running `adrv9002` driver on an AD-JUPITER-EBZ, ZCU102, ZC706 or ZedBoard, then
read back what the driver accepted. The driver exposes two write-only attributes on the
`adrv9002-phy` IIO device: `stream_config` (binary) and `profile_config` (text).

Two rules from the driver documentation shape everything here:

- **Stream first, then profile.** A new stream only takes effect with the profile loaded after it.
- **API version must match.** Profiles are tied to the ADRV9001 API version the driver was built
  with; the driver prints it at boot and exposes it as the debug attribute `api_version`.

Bundled: `scripts/adrv9002_profile_load.py` (run with the **host** Python that has `pylibiio`
0.x — `python3 -c "import iio; iio._lib.iio_device_attr_write_raw"` must succeed; libiio 1.x
bindings are rejected by the script — not the generation venv). It writes the stream with
`iio_device_attr_write_raw` because the binary contains NUL bytes; pyadi-iio's own
`write_stream` passes it as a C string and silently truncates at the first NUL.

## Workflow

1. **Inputs.** The profile `.json`, the `.stream` and the API version they target (from the
   `<name>.meta.json` written by `generate-adrv9002-profile`, or from the user), plus the board URI
   (`ip:<addr>`; Jupiter and Kuiper images run `iiod`, so `ip:` works from the host). Confirm the files exist and the stream is non-empty.
   **Always pass `--expect-api`.** For TES-generated files the user must tell you which API
   version TES targeted; without that, do not load.
2. **Know the board's API version before loading.** The script reads the `api_version` debug
   attribute itself and exits 3 **before writing anything** when it differs from `--expect-api`,
   or when it cannot read it at all (debugfs needs `iiod` running as root). If the pyadi-iio
   `get_property("api_version")` readback also fails, read it on the board first —
   `cat /sys/kernel/debug/iio/iio:device*/api_version` or `dmesg | grep -i adrv9002` over SSH or
   the labgrid shell — and only then pass `--force` **if** it matches. `--force` on a real
   mismatch is the user's explicit decision, never yours.
3. **Load.** Run the script (Commands). It sets a 30 s IIO timeout (profile loads are slow),
   writes `stream_config` then `profile_config`, and prints one JSON line of readback.
4. **Verify.** Compare the readback with `<name>.config.json`: `ssi_interface` (LVDS/CMOS) and
   `device_clk_hz` must match the config's `lvds` and `device_clock_frequency_khz × 1000`;
   `rx0_sample_rate` must equal `radio_cfg.rx_config[0].sample_rate_hz`; `duplex_mode` must match
   `fdd`. Channels the profile disabled return "No such device" on their attributes — expected.
5. **Report.** Give the user the readback (Outputs). Point them at
   the `configure-adrv9002` skill for LO/gain/ENSM (it also covers capturing RX data).

## Commands

```bash
python3 <skill-dir>/scripts/adrv9002_profile_load.py \
  --uri ip:<board-ip> \
  --stream ./adrv9002_profiles/<name>.stream \
  --profile ./adrv9002_profiles/<name>.json \
  --expect-api <api_version from <name>.meta.json>
```

Readback printed on success:

```json
{"api_version": "68.16.2", "uri": "ip:10.0.0.146", "device": "adrv9002-phy", "stream_bytes": 32768,
 "profile_bytes": 63446, "ssi_interface": "LVDS", "device_clk_hz": 38400000, "duplex_mode": "TDD",
 "rx0_sample_rate": 30720000, "rx0_rf_bandwidth": 18000000}
```

Options: `--force` (load despite an API mismatch — only when the user insists), `--device`
(IIO device name, default `adrv9002-phy`), `--timeout-ms` (default 30000).

Optional cross-check through the pyadi-iio MCP after loading:

```
connect_device(device_class="adrv9002", uri="ip:<board-ip>")
get_property(connection_id="<id>", property_name="profile")
get_property(connection_id="<id>", property_name="rx0_sample_rate")
```

Do not try to load through the MCP server: it has no raw-attribute or method-call tool, and
the device's `stream`/`profile` properties are write paths that go through the truncating
`write_stream`.

### Fallback A: host has no pylibiio, but the board has an IP

Copy both files to the board over SSH and write them with the shell — same order. Check the API
version first (the `cat api_version` line) and stop if it is not the profile's:

```bash
ssh root@<board-ip> 'cat /sys/kernel/debug/iio/iio:device*/api_version'
scp ./adrv9002_profiles/<name>.stream ./adrv9002_profiles/<name>.json root@<board-ip>:/tmp/
ssh root@<board-ip> 'cd $(dirname $(grep -l adrv9002-phy /sys/bus/iio/devices/*/name)) \
  && cat /tmp/<name>.stream > stream_config && cat /tmp/<name>.json > profile_config \
  && cat profile_config && cat in_voltage0_sampling_frequency'
```

### Fallback B: serial-only console (no IP route)

Move the bytes over the console with base64, using whatever shell-on-the-board tool you have
(e.g. a labgrid MCP `run_shell_command(session_id, "<cmd>")`, or pasted into a serial terminal). The stream is 32 KB and the profile ~63 KB, so send
them in chunks of a few KB per command and append:

```bash
# host side: produce chunks
base64 -w0 ./adrv9002_profiles/<name>.stream | fold -w 4000 > /tmp/stream.b64.chunks
base64 -w0 ./adrv9002_profiles/<name>.json   | fold -w 4000 > /tmp/profile.b64.chunks
```

```
run_shell_command(session_id, "cat /sys/kernel/debug/iio/iio:device*/api_version")
run_shell_command(session_id, ": > /tmp/s.b64; : > /tmp/p.b64")
run_shell_command(session_id, "echo '<chunk>' >> /tmp/s.b64")        # once per line of stream.b64.chunks
run_shell_command(session_id, "echo '<chunk>' >> /tmp/p.b64")        # once per line of profile.b64.chunks
run_shell_command(session_id, "base64 -d /tmp/s.b64 > /tmp/<name>.stream && base64 -d /tmp/p.b64 > /tmp/<name>.json && ls -l /tmp/<name>.*")
run_shell_command(session_id, "cd $(dirname $(grep -l adrv9002-phy /sys/bus/iio/devices/*/name)) && cat /tmp/<name>.stream > stream_config && cat /tmp/<name>.json > profile_config && cat profile_config && cat in_voltage0_sampling_frequency")
```

Confirm `ls -l` shows exactly the host file sizes before writing; a truncated stream loads
silently and the profile write then fails.

## Error table

| Symptom | Meaning / fix |
|---|---|
| exit 3 `driver api_version X != profile API Y` | Regenerate with the wheel for X (`generate-adrv9002-profile` skill, `--api X`); `--force` only on the user's explicit instruction |
| exit 3 `cannot verify the board's API version` | Read it on the board (fallback A/B first line, or `dmesg`); pass `--force` only when it equals `--expect-api` |
| exit 2 `this 'iio' module is not the pylibiio 0.x binding` | Host has libiio 1.x bindings; `pip install 'pylibiio<1'` against libiio 0.x, or use fallback A |
| exit 2 `device 'adrv9002-phy' not found; devices present: […]` | Wrong URI/board, or the driver did not probe (check `dmesg` on the board for `adrv9002`) |
| exit 2 `cannot open IIO context` | `iiod` not running / wrong IP / firewall; `iio_info -u ip:<addr>` from the host to confirm |
| exit 2 `profile load failed: [Errno …]` | The driver rejected the profile — `dmesg | tail` on the board gives the reason (TX without RX, wrong SSI vs bitstream, API mismatch when `--force` was used) |
| `warning: could not read debug attr api_version` (only with `--force`) | `iiod` not run as root or debugfs not mounted; you confirmed the version on the board yourself |
| attribute reads return `No such device` | That channel is disabled by the profile; expected |
| hangs ~30 s then times out | Normal profile load takes seconds; a hang means the device is wedged — `echo 1 > initialize` in the driver's debugfs dir on the board, or reboot |

## Outputs

Report the script's one-line JSON readback (shown under Commands) to the user, with the URI it
was loaded onto. No file is written.

## Success Criteria

- `api_version` on the board equals the profile's API version (or the user explicitly chose `--force`)
- The script exited 0 and the readback `rx0_sample_rate` equals the config's RX sample rate
- `ssi_interface` and `device_clk_hz` match the config
- The readback and the URI were reported to the user
