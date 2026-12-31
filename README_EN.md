# Lumix Nova · Native AirDrop for Panasonic LUMIX S5M2X

[中文](README.md) · [Contributing](CONTRIBUTING.md) · [Engineering plan in Chinese](PLAN.md)

Our goal is to select a full-resolution JPEG in camera playback, choose a nearby iPhone and send it directly to Photos via Apple's AirDrop prompt. The camera should work with USB disconnected, without a computer relay, companion app, router or internet connection.

**Research prototype. No installable camera release. No confirmed camera-to-iPhone transfers yet.** Our first target is the mainland China DC-S5M2X (MC8223X), firmware 2.7 (0274), running ARM64 Linux 4.19.124.

## What we have verified

| Environment | Evidence | Remaining question |
|---|---|---|
| Camera | [Read-only diagnostics](research/m3.md) confirmed firmware identity and [Wi-Fi state](stage1/wifi-recon-snapshot.json). | Can a temporary application run and exit cleanly? |
| Stock 0274 RAM experiment | [The device report](research/ram-inject-20261231.md) records restoration of the test value and command execution. | Nova startup, clean exit and recovery after reboot remain unverified. |
| Linux NAS and iPhone | [One 1080×1080 image arrived](sender/integration/m1.md) using Owly directly. | Nova Send was outside this test. File identity was not checked. |
| ARM64 QEMU | [Nova Send](sender/README.md) transferred a synthetic 21,896,213-byte JPEG over virtual networking with a byte-for-byte match on 160 MiB guests running Linux 4.19 and 6.1. | Camera throughput and reliability remain unknown. |
| Simulated controls | [BLE](sender/ble/) and [overlay](sender/overlay/README.md) tests cover prototype behavior. | Physical buttons, screen and Bluetooth remain unverified. |
| Driver build | [Offline ABI audit](radio-kmod/) covered six modules, 8,028 export CRCs and 818 versioned imports. | Camera driver operation and AWDL compatibility remain unconfirmed. |

## Where evidence would help

- [Temporary application runtime on stock firmware](docs/issues/runtime.md)
- [QCA9377-3 SDIO and AWDL compatibility](docs/issues/wireless.md)
- [Mapping the current playback selection to a JPEG](docs/issues/playback.md)

The [radio tools](radio-gate/README.md) cover enumeration, dry runs, explicitly confirmed transmit tests and passive statistics. [Two camera snapshots](research/m3.md) differ in their loaded modules. Neither confirms the SDIO driver binding. Full wireless validation is still pending. If a configuration proves unsuitable, we will document the limitation and reassess native AirDrop options.

VividGate Lite inspired the temporary setup and camera interaction design. Its [loopback experiment](sender/cmd/nova-lite/README.md) remains for historical reference. Hotspot galleries, Live Photos and phone companion apps are outside scope.

## Offline tests

Run from the repository root on Linux with Go 1.22+, a C toolchain for the race detector, Python 3, Bash and a POSIX shell. No camera or release binaries are required.

```bash
(cd sender && go test -race -count=1 ./... && go vet ./...)
python3 -B -m unittest discover -s stage1 -p 'test_*.py' -v
python3 -B -m unittest discover -s radio-gate -p 'test_*.py' -v
```

Keep diagnostics read-only. Do not flash firmware, write persistent storage or install experimental bundles on a camera. See [contribution and privacy guidelines](CONTRIBUTING.md) and [upstream credits](README.md#上游项目与致谢).
