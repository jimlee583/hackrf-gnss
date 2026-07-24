# gnss-sdr configuration (Phases 6–8)

Once Phase 5 (acquisition plot) demonstrates that the RF chain is healthy,
switch to [gnss-sdr](https://gnss-sdr.org/) for tracking, navigation-message
decoding, and PVT. This directory holds the reference config.

## Prerequisites

1. **External clock on HackRF `CLKIN`.** The stock crystal drifts too much
   for continuous DLL/PLL lock. A Leo Bodnar / NooElec TCXO or a GPSDO at
   10 MHz on `CLKIN` is strongly recommended.
2. **ANN-MB5 antenna with sky view** and HackRF bias-tee enabled
   (`bias=1`, matches the `osmosdr_args` in [hackrf_gps_l1.conf](hackrf_gps_l1.conf)).
3. **gnss-sdr installed** with `gr-osmosdr` support:
   ```sh
   # macOS (Homebrew)
   brew install gnss-sdr hackrf gr-osmosdr
   # Debian / Ubuntu
   sudo apt install gnss-sdr gr-osmosdr hackrf
   ```

## Live run

```sh
gnss-sdr --config_file=config/hackrf_gps_l1.conf
```

Look for tracking lines like `Tracking of GPS L1 C/A signal started on channel N for satellite GPS PRN xx`,
and a periodic PVT line like `Position at UTC ... = (lat, lon, h) m` once ≥4
satellites have decoded ephemerides (typically 30–60 s after tracking starts).

## Offline (file) run

Convert HackRF `cs8` to gnss-sdr's expected `gr_complex` (32-bit float I/Q)
and point the signal source at the file:

```sh
python3 -c "
import numpy as np
raw = np.fromfile('data/l1_capture.iq', dtype=np.int8).astype(np.float32)
raw.view(np.complex64)  # sanity: pair I/Q
raw.tofile('data/l1_capture.fc32')
"
```

Then edit the config to use `File_Signal_Source`:

```ini
SignalSource.implementation=File_Signal_Source
SignalSource.filename=data/l1_capture.fc32
SignalSource.item_type=gr_complex
SignalSource.sampling_frequency=2000000
SignalSource.repeat=false
```

## Tuning notes

- If acquisition never triggers, widen `Acquisition_1C.doppler_max` (10–15 kHz)
  and/or lower `Acquisition_1C.pfa` toward 0.001.
- If tracking loses lock repeatedly, first verify the external clock;
  otherwise widen `Tracking_1C.pll_bw_hz` to 40–50 Hz.
- Sample rate can be bumped to 4 Msps (`internal_fs_sps=4000000` and match
  `SignalSource.sampling_frequency`) for slightly cleaner correlator output
  if USB and CPU keep up.
