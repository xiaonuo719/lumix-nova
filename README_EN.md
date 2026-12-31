# Lumix Nova · In-camera AirDrop

Select one JPEG in playback on a LUMIX DC-S5M2X, choose a nearby iPhone and accept the original in Photos via system AirDrop. The camera must send with USB disconnected, without a computer, router, internet connection or companion app.

**Research prototype. No installable release. Zero verified camera-to-iPhone transfers.** The first target is the Chinese DC-S5M2X on stock firmware 2.7 (0274).

A [Linux host running Owly](sender/integration/m1.md) delivered a test image to an iPhone. [Simulated radios](sender/integration/hwsim/README.md) passed AWDL discovery and byte comparisons in ARM64 QEMU. The camera still needs an independent [runtime](docs/issues/runtime.md), [wireless verification](docs/issues/wireless.md) and reliable [playback selection](docs/issues/playback.md). Use only read-only diagnostics or verified volatile execution. No flashing or persistent writes.

## Offline tests

Use Linux with Go 1.22+, a race-compatible C toolchain, Python 3, Bash and a POSIX shell.

```bash
(cd sender && go test -race -count=1 ./... && go vet ./...)
python3 -B -m unittest discover -s radio-gate
```

[中文](README.md) · [Sender](sender/README.md) · [Contributing and licenses](CONTRIBUTING.md)
