#!/usr/bin/env bash
# Capture GPS L1 (1575.42 MHz) IQ from a HackRF One and write a JSON sidecar.
#
# Antenna: u-blox ANN-MB5-00-00 (L1/L5 active, 3.0-5.0 V, ~17 mA typ.).
# HackRF bias-tee is 3.3 V / 50 mA, well within the antenna's range, so
# antenna power ("-p 1") is enabled by default.
#
# Usage:
#   scripts/capture_l1.sh [OUTPUT_BASENAME]
#
# Optional environment overrides (all values in HackRF units):
#   HACKRF_FREQ_HZ        Center frequency in Hz (default 1575420000)
#   HACKRF_RATE_SPS       Sample rate in samples/s (default 2000000)
#   HACKRF_DURATION_S     Capture duration in seconds (default 20)
#   HACKRF_LNA_DB         LNA gain 0-40 in steps of 8 (default 32)
#   HACKRF_VGA_DB         VGA gain 0-62 in steps of 2 (default 30)
#   HACKRF_AMP            RF amp 0/1 (default 0; enable only if signal weak)
#   HACKRF_BIAS           Antenna bias-tee 0/1 (default 1 for ANN-MB5)
#   HACKRF_CLOCK          Clock source label for the sidecar (default "internal")
#   HACKRF_LOCATION       Free-form location string (default "")
#   HACKRF_NOTES          Free-form notes for the sidecar (default "")
#   OUTPUT_DIR            Output directory (default ./data)

set -euo pipefail

: "${HACKRF_FREQ_HZ:=1575420000}"
: "${HACKRF_RATE_SPS:=2000000}"
: "${HACKRF_DURATION_S:=20}"
: "${HACKRF_LNA_DB:=32}"
: "${HACKRF_VGA_DB:=30}"
: "${HACKRF_AMP:=0}"
: "${HACKRF_BIAS:=1}"
: "${HACKRF_CLOCK:=internal}"
: "${HACKRF_LOCATION:=}"
: "${HACKRF_NOTES:=}"
: "${OUTPUT_DIR:=data}"

if ! command -v hackrf_transfer >/dev/null 2>&1; then
  echo "error: hackrf_transfer not found in PATH" >&2
  echo "install via 'brew install hackrf' (macOS) or your distro's hackrf package" >&2
  exit 1
fi

BASENAME="${1:-l1_capture_$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "${OUTPUT_DIR}"
IQ_PATH="${OUTPUT_DIR}/${BASENAME}.iq"
META_PATH="${IQ_PATH}.json"

# Number of complex samples = rate * duration; hackrf_transfer's -n counts
# I+Q byte pairs (one complex sample) at 8 bits per component.
NUM_SAMPLES=$(python3 -c "print(int(${HACKRF_RATE_SPS} * ${HACKRF_DURATION_S}))")

UTC_START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

echo "Capturing:"
echo "  center_hz     = ${HACKRF_FREQ_HZ}"
echo "  sample_rate   = ${HACKRF_RATE_SPS}"
echo "  duration_s    = ${HACKRF_DURATION_S}"
echo "  lna_db        = ${HACKRF_LNA_DB}"
echo "  vga_db        = ${HACKRF_VGA_DB}"
echo "  amp_enabled   = ${HACKRF_AMP}"
echo "  bias_enabled  = ${HACKRF_BIAS}"
echo "  clock         = ${HACKRF_CLOCK}"
echo "  output        = ${IQ_PATH}"

hackrf_transfer \
  -r "${IQ_PATH}" \
  -f "${HACKRF_FREQ_HZ}" \
  -s "${HACKRF_RATE_SPS}" \
  -n "${NUM_SAMPLES}" \
  -l "${HACKRF_LNA_DB}" \
  -g "${HACKRF_VGA_DB}" \
  -a "${HACKRF_AMP}" \
  -p "${HACKRF_BIAS}"

# Write the JSON sidecar via python, passing values through the environment
# (portable across macOS's default /bin/bash 3.2 and modern bash/zsh).
export META_PATH UTC_START
export HACKRF_FREQ_HZ HACKRF_RATE_SPS HACKRF_DURATION_S
export HACKRF_LNA_DB HACKRF_VGA_DB HACKRF_AMP HACKRF_BIAS
export HACKRF_CLOCK HACKRF_LOCATION HACKRF_NOTES

python3 - <<'PY'
import json
import os

def _opt(v: str | None) -> str | None:
    return v if v not in (None, "") else None

meta = {
    "center_hz": float(os.environ["HACKRF_FREQ_HZ"]),
    "sample_rate_sps": float(os.environ["HACKRF_RATE_SPS"]),
    "duration_s": float(os.environ["HACKRF_DURATION_S"]),
    "bytes_per_sample": 2,
    "format": "cs8",
    "lna_db": int(os.environ["HACKRF_LNA_DB"]),
    "vga_db": int(os.environ["HACKRF_VGA_DB"]),
    "amp_enabled": bool(int(os.environ["HACKRF_AMP"])),
    "bias_enabled": bool(int(os.environ["HACKRF_BIAS"])),
    "antenna": "u-blox ANN-MB5-00-00",
    "clock": os.environ["HACKRF_CLOCK"],
    "utc_start": os.environ["UTC_START"],
    "location": _opt(os.environ.get("HACKRF_LOCATION")),
    "notes": _opt(os.environ.get("HACKRF_NOTES")),
}
out = os.environ["META_PATH"]
with open(out, "w") as f:
    json.dump(meta, f, indent=2)
print(f"wrote sidecar: {out}")
PY

echo "done."
