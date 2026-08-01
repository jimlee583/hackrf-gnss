# HackRF GNSS Receiver

An offline **GPS L1 C/A software-defined receiver** built around a **HackRF One**
and a **u-blox ANN-MB5-00-00** active antenna. Phases 1–5 (capture, antenna
verification, C/A code generation, acquisition, plots) are implemented in
this Python package. Phases 6–8 (tracking, navigation-message decoding,
position fix) are delegated to [gnss-sdr](https://gnss-sdr.org/) using the
config in [`config/hackrf_gps_l1.conf`](config/hackrf_gps_l1.conf).

## Contents

- [Hardware](#hardware)
- [How to run](#how-to-run)
  - [Install](#1-install)
  - [Verify with the test suite](#2-verify-with-the-test-suite)
  - [Capture IQ from the HackRF](#3-capture-iq-from-the-hackrf)
  - [Antenna / noise verification](#4-antenna--noise-verification)
  - [Acquisition + plots](#5-acquisition--plots)
  - [Tracking, NAV, and position (gnss-sdr)](#6-tracking-nav-and-position-gnss-sdr)
- [How it works](#how-it-works)
  - [The GPS L1 C/A signal](#the-gps-l1-ca-signal)
  - [Pipeline overview](#pipeline-overview)
  - [Capture and IQ format](#capture-and-iq-format)
  - [C/A code generation](#ca-code-generation)
  - [Parallel FFT acquisition](#parallel-fft-acquisition)
  - [Detection metric and plots](#detection-metric-and-plots)
  - [Handoff to gnss-sdr](#handoff-to-gnss-sdr)
- [Repository layout](#repository-layout)
- [Caveats and pitfalls](#caveats-and-pitfalls)

## Hardware

- **SDR:** HackRF One. Bias-tee output: **3.3 V, ≤50 mA**.
- **Antenna:** [u-blox ANN-MB5-00-00](https://www.u-blox.com/en/product/ann-mb5-antenna),
  L1/L5 active, **3.0–5.0 V @ ~17 mA typ.** — comfortably within HackRF spec.
- **Clock (required for Phase 6+):** external TCXO or GPSDO on HackRF `CLKIN`.
  The stock 25 MHz oscillator drifts too much for continuous DLL/PLL lock.
- **`hackrf_transfer` in `$PATH`:** `brew install hackrf` (macOS) or your
  distro's `hackrf` package.

---

## How to run

### 1. Install

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
```

This installs `numpy`, `scipy`, `matplotlib`, `pytest`, and registers two
console scripts:

- `hackrf-gnss-noise-check` — Phase 2 antenna verification
- `hackrf-gnss-acquire`     — Phase 4/5 acquisition + plots

### 2. Verify with the test suite

```sh
pytest -q
```

52 tests exercise every module:

- **C/A codes** — first 10 chips of PRN 1–10 match the octal values published
  in IS-GPS-200 table 3-Ia; all 32 PRNs are 1023 chips long and bipolar;
  autocorrelation and cross-correlation obey the Gold-code 3-valued property
  (off-peak ≤ 65).
- **Acquisition** — synthetic PRN 5 at −10 dB SNR is recovered with correct
  Doppler and code phase; absent PRNs are correctly rejected.

### 3. Capture IQ from the HackRF

The [`scripts/capture_l1.sh`](scripts/capture_l1.sh) wrapper runs
`hackrf_transfer` with sensible defaults and writes a JSON sidecar next to
the `.iq` file.

```sh
# 20 s outdoor capture at L1, 2 Msps, bias-tee on (defaults)
./scripts/capture_l1.sh outdoor_20s
```

Produces:

- `data/outdoor_20s.iq`      — interleaved `int8` I/Q (~80 MB for 20 s at 2 Msps)
- `data/outdoor_20s.iq.json` — center freq, rate, gains, bias, clock, UTC, antenna

All settings can be overridden via environment variables — see the header of
[`scripts/capture_l1.sh`](scripts/capture_l1.sh). Common ones:

| Variable | Default | Meaning |
|---|---|---|
| `HACKRF_FREQ_HZ` | `1575420000` | Center frequency (GPS L1) |
| `HACKRF_RATE_SPS` | `2000000` | Sample rate |
| `HACKRF_DURATION_S` | `20` | Capture length (seconds) |
| `HACKRF_LNA_DB` | `32` | LNA gain (0–40, step 8) |
| `HACKRF_VGA_DB` | `30` | VGA gain (0–62, step 2) |
| `HACKRF_AMP` | `0` | Extra RF amp (0/1) |
| `HACKRF_BIAS` | `1` | Antenna bias-tee (0/1) |
| `HACKRF_CLOCK` | `internal` | Label for the sidecar |
| `HACKRF_LOCATION` | *(empty)* | Free-form location |

For gnss-sdr work later, capture at least 90 seconds so a full ephemeris can
be decoded:

```sh
HACKRF_DURATION_S=120 ./scripts/capture_l1.sh outdoor_120s
```

### 4. Antenna / noise verification

Prove the active antenna + bias path is alive by comparing captures with and
without bias-tee power. GPS itself is buried below noise, so we look at
**broadband** RMS and mean PSD — a working LNA raises the noise floor by a
clearly visible amount.

Use **LNA 40 / VGA 40** for this A/B (higher than the default capture gains)
so antenna noise clears the HackRF's quantization floor. The helper script
does both captures and the comparison:

```sh
# 5 s at 1300 MHz (outside the ANN-MB5 SAW)
./scripts/noise_bias_test.sh
# same duration at GPS L1
./scripts/noise_bias_test.sh 5 1575.42
# longer out-of-band run
./scripts/noise_bias_test.sh 10 1300
```

Note that zsh does not treat `#` as a comment interactively unless you
`setopt interactive_comments`, so keep comments on their own line when
copy-pasting.

A working ANN-MB5 is much noisier **in-band** (1575.42 MHz) than out-of-band
(1300 MHz) with bias on. Compare the two bias-on ΔRMS values; a flat pair
means the antenna LNA/filter path is not contributing.

Or run the steps by hand:

```sh
HACKRF_BIAS=0 HACKRF_LNA_DB=40 HACKRF_VGA_DB=40 HACKRF_DURATION_S=5 \
  ./scripts/capture_l1.sh biasoff_5s
HACKRF_BIAS=1 HACKRF_LNA_DB=40 HACKRF_VGA_DB=40 HACKRF_DURATION_S=5 \
  ./scripts/capture_l1.sh biason_5s

hackrf-gnss-noise-check data/biasoff_5s.iq data/biason_5s.iq \
  --label biasoff --label biason
```

All capture paths must precede the `--label` flags — `captures` is a greedy
positional argument, so interleaving them is an error.

Sample report:

```
label                     samples       RMS   peak   PSD(dB)  bias  LNA  VGA
------------------------------------------------------------------------------
biasoff                  2000000      4.12    28     42.15     off   40   40
biason                   2000000     11.87    64     50.98     on    40   40

deltas vs 'biasoff':
  biason                 ΔRMS = +9.19 dB   ΔPSD = +8.83 dB
```

A **~5–15 dB** rise in RMS / PSD indicates the LNA is powered and the RF
path is intact. No change → wiring or bias-voltage problem; investigate
before continuing.

### 5. Acquisition + plots

Run the parallel-FFT search over all 32 PRNs against a capture:

```sh
hackrf-gnss-acquire data/outdoor_20s.iq \
  --doppler-range 6000 --doppler-step 250 \
  --noncoherent 10 --save-top 3
```

Two outputs go to `figures/`:

- `outdoor_20s_summary.png` — bar chart of peak-to-mean metric per PRN,
  with detections highlighted and their Doppler annotated.
- `outdoor_20s_prnNN_surface.png` — one 2-D correlation surface (Doppler ×
  code phase) per top-N detected satellite, red `+` on the peak.

Text detection table printed to stdout looks like:

```
PRN  DET    metric   SNR(dB)  Doppler(Hz)  code_phase(chips)
------------------------------------------------------------
  5  YES     22.67     13.56       1000.0             772.88
  ...
```

**Exit code:** `0` if at least one PRN is detected, `1` if none. Useful in
scripts.

Key CLI flags (`hackrf-gnss-acquire --help` for all):

| Flag | Default | Effect |
|---|---|---|
| `--doppler-range` | `6000` | Half-range in Hz (search is `±range`) |
| `--doppler-step`  | `250`  | Doppler bin spacing in Hz |
| `--noncoherent`   | `10`   | Number of 1 ms blocks summed non-coherently |
| `--threshold`     | `8.0`  | Peak/mean threshold for a detection |
| `--prns`          | `1-32` | Range `a-b` or comma-separated list |
| `--save-top N`    | `0`    | Save correlation-surface plots for top-N PRNs |
| `--sample-rate`   | *(auto)* | Overrides sidecar; needed if there is no sidecar |

### 6. Tracking, NAV, and position (gnss-sdr)

Once Phase 5 shows real satellites, switch to gnss-sdr for continuous
tracking → 50 bps NAV decode → pseudoranges → PVT. See
[`config/README.md`](config/README.md) for setup. Live invocation:

```sh
gnss-sdr --config_file=config/hackrf_gps_l1.conf
```

**External clock strongly recommended before this step.**

---

## How it works

### The GPS L1 C/A signal

Every GPS satellite continuously transmits a 1575.42 MHz L-band carrier
modulated by two things:

1. A satellite-specific **1023-chip pseudorandom "C/A" code** at 1.023 MHz,
   repeating every **1 ms**. This is a Gold code with excellent
   autocorrelation and near-orthogonal cross-correlation properties — the
   basis of GPS's CDMA scheme.
2. A **50 bps navigation message** modulo-2 added on top, which carries the
   satellite's ephemeris, clock corrections, and almanac. One nav bit
   spans **20 C/A code periods** (20 ms).

At the receiver antenna, the signal from any single satellite is roughly
**20 dB below the thermal noise floor**. It only becomes visible after
correlating against the correct PRN code, which spreads the noise but
concentrates the signal energy — a processing gain of
$10\log_{10}(1023) \approx 30\ \text{dB}$ per 1 ms period.

To acquire a satellite from a cold start, we need to jointly estimate
three unknowns:

- **PRN number** (which satellite is present, 1..32)
- **Code phase** (where the 1023-chip sequence starts in our buffer)
- **Doppler** (∆f from the ±5 kHz satellite motion + local oscillator error)

### Pipeline overview

```mermaid
flowchart LR
  hackrf["HackRF One"] --> capture["capture_l1.sh"]
  capture --> iq["data/*.iq + .json"]
  iq --> noise["noise_check"]
  iq --> acq["acquire"]
  prns["ca_codes: PRN 1..32"] --> acq
  acq --> table["detection table"]
  acq --> plots["figures/*.png"]
  iq --> gnss["gnss-sdr"]
  ext["ext TCXO/GPSDO"] --> gnss
  gnss --> pvt["PVT / lat, lon"]
```

Phases 1–5 all operate **offline** on the `.iq` file. That makes debugging
repeatable and lets you keep a "golden" outdoor capture that you can run
new algorithms against forever.

### Capture and IQ format

HackRF's `hackrf_transfer` produces **`cs8`** files: pairs of signed 8-bit
integers, alternating I and Q, with the RF center frequency shifted to DC
(complex baseband). At 2 Msps that's 4 MB/s (8 bits × 2 channels).

The Python side reads these back through
[`hackrf_gnss.io.read_iq_cs8`](src/hackrf_gnss/io.py), which mmap-loads the
file, reshapes it into `(N, 2)`, and returns a `complex64` array. Every
capture has a JSON sidecar
([`CaptureMetadata`](src/hackrf_gnss/io.py)) recording sample rate, gains,
bias state, clock source, UTC timestamp, and antenna — everything downstream
needs to interpret the raw bytes.

### C/A code generation

[`hackrf_gnss.ca_codes`](src/hackrf_gnss/ca_codes.py) implements the two
10-bit linear-feedback shift registers specified in IS-GPS-200 §3.3.2:

- **G1**: feedback taps `[3, 10]`, output tap `10`.
- **G2**: feedback taps `[2, 3, 6, 8, 9, 10]`, output is the XOR of two
  register positions whose choice depends on the PRN number (the "G2i
  phase taps" from table 3-Ia).

Both registers start at all-ones. Each satellite's 1023-chip code is
$G_1(k) \oplus G_2^{(i)}(k)$ for $k = 0..1022$, mapped from `{0,1}` to
bipolar `{+1,-1}` for use in correlation. Results are cached with
`lru_cache` so repeated calls are free.

`ca_code_upsampled(prn, fs)` returns the code sampled at the ADC rate `fs`
using nearest-neighbor chip lookup — perfectly appropriate because C/A is
a square wave, and higher-order interpolation would only introduce
ringing without adding information.

### Parallel FFT acquisition

The heart of the receiver is
[`hackrf_gnss.acquisition.acquire_prn`](src/hackrf_gnss/acquisition.py).
For a single PRN and a Doppler grid, it computes the correlation between
the incoming IQ and the local replica for **every possible code phase** in
one FFT, exploiting the identity

$$
\text{corr}(x, c)[m] = \mathrm{IFFT}\bigl(\mathrm{FFT}(x)\cdot \overline{\mathrm{FFT}(c)}\bigr)[m]
$$

for signals of length $N$ (one 1 ms code period = 2000 samples at 2 Msps).

Concretely, for each Doppler bin $f_d$:

1. Mix the block down by $e^{-j 2\pi f_d t}$ (removes carrier + Doppler).
2. FFT the mixed block.
3. Multiply element-wise by the pre-computed $\overline{\mathrm{FFT}(c_\mathrm{PRN})}$.
4. Inverse FFT → complex correlation vs. code phase.
5. Take $|.|^2$ and accumulate into a `(n_doppler, N)` **non-coherent sum**
   over `--noncoherent` successive 1 ms blocks.

Non-coherent integration doesn't require phase alignment across blocks (the
navigation-bit boundary would break coherent integration past 20 ms
anyway), so summing 10–20 ms of `|corr|²` boosts detection reliably.

After the search, the peak location gives:

- **Doppler bin** → estimated Doppler in Hz (`--doppler-step` resolution).
- **Sample offset within the block** → code phase in chips, via
  `chips = sample_idx · 1023 / N`.

### Detection metric and plots

The detection metric is **peak / mean of the `|correlation|²` surface**:
after despreading, a real satellite produces one sharp spike surrounded by
noise, so its peak-to-average ratio is large (10–30×). Absent satellites
yield a flat noise surface with peak-to-average close to `ln(N)` for
exponential-distributed samples (~2–3×). A threshold of **8** cleanly
separates the two regimes at the SNR levels the HackRF sees outdoors.

[`hackrf_gnss.plots`](src/hackrf_gnss/plots.py) renders the two figures:

- **Summary bar chart** — one bar per PRN, green if `metric ≥ threshold`,
  gray otherwise, with the estimated Doppler annotated above each detection.
- **Correlation surface** — the full 2-D `|corr|²` array for a single PRN,
  with a red `+` marker on the peak. This is your visual sanity check that
  the peak is a real satellite and not an artifact.

### Handoff to gnss-sdr

Building continuous **tracking loops** (DLL for code phase, PLL/FLL for
carrier), a **subframe-aware NAV decoder** (parity, preambles, TOW,
ephemeris), and a **PVT** stage (pseudoranges + weighted least squares →
ECEF → lat/lon) from scratch is a multi-month project. gnss-sdr already
does all of it; this repo provides a HackRF-tuned config in
[`config/hackrf_gps_l1.conf`](config/hackrf_gps_l1.conf) with:

- `Osmosdr_Signal_Source` with `bias=1` for the ANN-MB5,
- 8 parallel GPS L1 C/A channels,
- `GPS_L1_CA_PCPS_Acquisition` + `GPS_L1_CA_DLL_PLL_Tracking`,
- `GPS_L1_CA_Telemetry_Decoder` for the 50 bps NAV message,
- `RTKLIB_PVT` for the position solution (with iono + tropo corrections).

Details, including the offline `File_Signal_Source` variant for post-
processing the same golden IQ file, are in
[`config/README.md`](config/README.md).

---

## Repository layout

| Path | Purpose |
|---|---|
| [`scripts/capture_l1.sh`](scripts/capture_l1.sh) | HackRF capture with JSON sidecar (Phase 1) |
| [`scripts/noise_bias_test.sh`](scripts/noise_bias_test.sh) | Bias on/off noise check at LNA/VGA 40 (Phase 2) |
| [`src/hackrf_gnss/io.py`](src/hackrf_gnss/io.py) | `cs8` IQ reader + `CaptureMetadata` |
| [`src/hackrf_gnss/ca_codes.py`](src/hackrf_gnss/ca_codes.py) | 32 GPS L1 C/A PRN codes (Phase 3) |
| [`src/hackrf_gnss/acquisition.py`](src/hackrf_gnss/acquisition.py) | Parallel FFT acquisition (Phase 4) |
| [`src/hackrf_gnss/plots.py`](src/hackrf_gnss/plots.py) | Detection table + surface plots (Phase 5) |
| [`src/hackrf_gnss/cli/noise_check.py`](src/hackrf_gnss/cli/noise_check.py) | `hackrf-gnss-noise-check` (Phase 2) |
| [`src/hackrf_gnss/cli/acquire.py`](src/hackrf_gnss/cli/acquire.py) | `hackrf-gnss-acquire` (Phase 4/5) |
| [`config/hackrf_gps_l1.conf`](config/hackrf_gps_l1.conf) | gnss-sdr config (Phase 6–8) |
| [`config/README.md`](config/README.md) | External clock + gnss-sdr usage |
| [`tests/`](tests/) | pytest suite (C/A codes + synthetic acquisition) |

---

## Caveats and pitfalls

- **GPS is CDMA below noise.** Phase 2's noise-check compares *broadband*
  power. You will **never** see a satellite as a spectral peak in a raw
  FFT of the antenna output — detection happens after despreading in
  Phase 4.
- **Stock HackRF clock is fine for Phases 1–5, but not for 6–8.** The
  ±30 ppm crystal drifts several kHz over a 1-minute capture, defeating
  the narrow tracking loops. Add a TCXO or GPSDO to `CLKIN` before
  spending time on gnss-sdr.
- **Bias-tee current cap.** HackRF sources at most 50 mA at 3.3 V. ANN-MB5
  draws ~17 mA and is safe. If you swap antennas, re-check the supply
  spec and use an external bias-T for any 5 V-only unit.
- **Sample-rate ceiling.** 2 Msps is the safe default; 4 Msps improves
  anti-aliasing but pushes HackRF's USB and analog filter. Bump only if
  captures come back with zero dropped samples.
- **Indoor captures usually fail.** GPS L-band is attenuated 20–40 dB by
  a typical roof. Test outdoors or with a window sky view.
- **Correlation-surface plots are large in memory.** `--save-top 32` will
  keep 32 × `(n_doppler, N)` float32 arrays in RAM simultaneously. Keep
  the top-N small (1–5) unless you have gigabytes to spare.
