# libadrv9002-iio
Profile generation library for ADRV9002/3/4 transceivers

This repo hosts documentation and examples for the libadrv9002-iio library. The library itself is provided by prebuilt binaries which are accessible through the documentation installation page.

## Documentation

The documentation for the library can be found [here](https://analogdevicesinc.github.io/libadrv9002-iio/).

## Claude Code skills

The [`skills/`](skills) directory contains Claude Code skills for working with ADRV9002-family
boards (AD-JUPITER-EBZ, ZCU102, ZC706, ZedBoard):

| Skill | Description |
|---|---|
| `generate-adrv9002-profile` | Generate a profile JSON and stream binary with the library's Python binding (replaces the TES GUI step) |
| `load-adrv9002-profile` | Load a generated profile and stream onto a board over libiio and verify the readback |
| `configure-adrv9002` | Set runtime parameters (LO, gain, ENSM, attenuation, NCO, tracking) through the pyadi-iio MCP server |

The library wheel is downloaded only after the user accepts the library license; see the
documentation for details.

## Licensing

This repo contains two license that cover different aspects of the library:
1. The library itself is licensed under the an ADI proprietary license. The license can be found in the [LICENSE_Library](LICENSE_library.pdf) file.
2. The documentation and examples are licensed under the [MIT license](LICENSE_repo.md).

## Support
There are two ways to get support for the libadrv9002-iio library depending on your needs:
1. Bugs and issues should be reported through the [GitHub issue tracker](https://github.com/analogdevicesinc/libadrv9002-iio/issues)
2. Questions should be asked on the [Analog Devices EngineerZone Software Interface Tools forum](https://ez.analog.com/sw-interface-tools/)