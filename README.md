# HackRF GNSS Receiver

Offline GPS L1 C/A software receiver built around a **HackRF One** and a
**u-blox ANN-MB5-00-00** active antenna. The Python package handles capture,
antenna verification, C/A code generation, and acquisition + plots.
Tracking, navigation-message decoding, and position solution are handled by
[gnss-sdr](https://gnss-sdr.org/) via the config in
[`config/hackrf_gps_l1.conf`](config/hackrf_gps_l1.conf).

## Hardware

- **SDR:** HackRF One (bias-tee: 3.3 V / 50 mA).
- **Antenna:** [u-blox ANN-MB5](https://www.u-blox.com/en/product/ann-mb5-antenna),
  L1/L5 active, 3.0–5.0 V @ ~17 mA — compatible with HackRF bias-tee.
- **Clock (recommended for Phase 6+):** external TCXO or GPSDO on HackRF `CLKIN`.

## Quick start

```sh
# 1. Install
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

# 2. Verify code generation and acquisition on synthetic data
pytest -q

# 3. Capture 20 s of L1 outdoors (antenna power on by default)
./scripts/capture_l1.sh outdoor_20s

# 4. Compare bias off vs on to prove the LNA is alive
HACKRF_BIAS=0 ./scripts/capture_l1.sh biasoff_5s
HACKRF_BIAS=1 ./scripts/capture_l1.sh biason_5s
hackrf-gnss-noise-check \
  --label "bias off" data/biasoff_5s.iq \
  --label "bias on"  data/biason_5s.iq

# 5. Acquisition + plot (MVP exit)
hackrf-gnss-acquire data/outdoor_20s.iq --save-top 3
```

## Repository layout

| Path | Purpose |
|---|---|
| [`scripts/capture_l1.sh`](scripts/capture_l1.sh) | HackRF capture with JSON sidecar (Phase 1) |
| [`src/hackrf_gnss/io.py`](src/hackrf_gnss/io.py) | Read/write `cs8` IQ + metadata |
| [`src/hackrf_gnss/ca_codes.py`](src/hackrf_gnss/ca_codes.py) | 32 GPS L1 C/A PRN codes (Phase 3) |
| [`src/hackrf_gnss/acquisition.py`](src/hackrf_gnss/acquisition.py) | FFT acquisition search (Phase 4) |
| [`src/hackrf_gnss/plots.py`](src/hackrf_gnss/plots.py) | Detection table + surface plots (Phase 5) |
| [`src/hackrf_gnss/cli/noise_check.py`](src/hackrf_gnss/cli/noise_check.py) | `hackrf-gnss-noise-check` (Phase 2) |
| [`src/hackrf_gnss/cli/acquire.py`](src/hackrf_gnss/cli/acquire.py) | `hackrf-gnss-acquire` (Phase 4/5) |
| [`config/hackrf_gps_l1.conf`](config/hackrf_gps_l1.conf) | gnss-sdr config (Phase 6–8) |
| [`config/README.md`](config/README.md) | External clock + gnss-sdr usage |
| [`tests/`](tests/) | Pytest suite (C/A codes + synthetic acquisition) |

## Capture defaults

| Setting | Value | Notes |
|---|---|---|
| Center | 1 575 420 000 Hz | GPS L1 |
| Sample rate | 2 000 000 Sps | Bump to 4 Msps if USB/CPU allow |
| Format | `cs8` interleaved int8 IQ | `hackrf_transfer` native |
| LNA | 32 dB | Fixed; adjust to avoid saturation |
| VGA | 30 dB | Fixed |
| Bias | on | ANN-MB5 within HackRF spec |
| Duration | 20 s | 90+ s for gnss-sdr NAV/PVT |

Override any of these via environment variables — see the top of
[`scripts/capture_l1.sh`](scripts/capture_l1.sh).

## What each phase produces

1. **Capture** → `data/<name>.iq` + `data/<name>.iq.json` sidecar.
2. **Noise check** → RMS / peak / mean-PSD table showing bias-on vs bias-off delta.
3. **C/A codes** → PRN 1..32 verified against IS-GPS-200 octal first-10-chips.
4. **Acquisition** → per-PRN peak metric + Doppler + code phase.
5. **Plot** → `figures/<capture>_summary.png` bar chart of detected SVs, and
   optional `<capture>_prnNN_surface.png` correlation surfaces.
6–8. **Tracking → NAV → PVT** → run gnss-sdr against the same antenna, see
   [`config/README.md`](config/README.md).

## Notes and caveats

- GPS C/A is CDMA well below thermal noise. The Phase 2 noise-check compares
  broadband power (LNA on vs off); **satellites will not appear as spectral
  peaks** in a raw FFT — detection happens only after despreading (Phase 4).
- Stock HackRF crystal is usually fine for Phases 1–5. It typically fails
  Phases 6–8. Add a TCXO/GPSDO to `CLKIN` before spending time on tracking.
- The bias-tee draws ~17 mA for ANN-MB5, comfortably under HackRF's 50 mA cap.
  If you ever swap to a different antenna, re-check its supply spec before
  enabling `-p 1`.
