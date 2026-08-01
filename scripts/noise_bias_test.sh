#!/usr/bin/env bash
# Bias-tee A/B noise check at high IF gain so antenna noise clears the
# HackRF quantization floor (LNA 40 / VGA 40). Captures bias-off then
# bias-on and runs hackrf-gnss-noise-check.
#
# Defaults to 1300 MHz (outside the ANN-MB5 L1 SAW) so you can compare
# against an L1 run. Pass 1575.42 as FREQ_MHZ for in-band.
#
# Usage:
#   scripts/noise_bias_test.sh [DURATION_S] [FREQ_MHZ]
#
# Examples:
#   scripts/noise_bias_test.sh              # 5 s at 1300 MHz
#   scripts/noise_bias_test.sh 5 1300       # same, explicit
#   scripts/noise_bias_test.sh 5 1575.42    # GPS L1 in-band
#
# Optional environment overrides (passed through to capture_l1.sh):
#   HACKRF_FREQ_HZ, HACKRF_LNA_DB, HACKRF_VGA_DB, HACKRF_AMP, OUTPUT_DIR, etc.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DURATION_S="${1:-5}"
FREQ_MHZ="${2:-}"

# Validate up front: an unquoted '#' from a shell without interactive_comments
# (zsh's default) otherwise reaches python3 and dies with a syntax error.
die() { echo "error: $*" >&2; exit 2; }

[[ "${DURATION_S}" =~ ^[0-9]+(\.[0-9]+)?$ ]] \
  || die "DURATION_S must be a positive number, got '${DURATION_S}'"
[[ -z "${FREQ_MHZ}" || "${FREQ_MHZ}" =~ ^[0-9]+(\.[0-9]+)?$ ]] \
  || die "FREQ_MHZ must be a number in MHz, got '${FREQ_MHZ}'"
(( $# <= 2 )) \
  || die "expected at most 2 arguments (DURATION_S FREQ_MHZ), got $#: $*"

# High gain so DC-offset-dominated RMS still has headroom for antenna noise.
export HACKRF_LNA_DB="${HACKRF_LNA_DB:-40}"
export HACKRF_VGA_DB="${HACKRF_VGA_DB:-40}"
export HACKRF_DURATION_S="${DURATION_S}"
export OUTPUT_DIR="${OUTPUT_DIR:-${ROOT}/data}"

if [[ -n "${FREQ_MHZ}" ]]; then
  # Second arg is MHz (e.g. 1300 or 1575.42).
  export HACKRF_FREQ_HZ="$(python3 -c "print(int(round(float('${FREQ_MHZ}') * 1e6)))")"
elif [[ -z "${HACKRF_FREQ_HZ:-}" ]]; then
  # Out-of-band default: below the ANN-MB5 L1 SAW passband.
  export HACKRF_FREQ_HZ=1300000000
fi

# Compact label for filenames (1300mhz, 1575mhz, ...).
FREQ_TAG="$(python3 -c "print(f'{float(${HACKRF_FREQ_HZ})/1e6:.0f}mhz')")"

OFF_NAME="biasoff_${DURATION_S}s_${FREQ_TAG}_lna${HACKRF_LNA_DB}_vga${HACKRF_VGA_DB}"
ON_NAME="biason_${DURATION_S}s_${FREQ_TAG}_lna${HACKRF_LNA_DB}_vga${HACKRF_VGA_DB}"

echo "Noise bias test: freq=${HACKRF_FREQ_HZ} Hz (${FREQ_TAG})  LNA=${HACKRF_LNA_DB} dB  VGA=${HACKRF_VGA_DB} dB  duration=${DURATION_S}s"
echo

echo "=== capture 1/2: bias OFF ==="
HACKRF_BIAS=0 "${ROOT}/scripts/capture_l1.sh" "${OFF_NAME}"
echo

echo "=== capture 2/2: bias ON ==="
HACKRF_BIAS=1 "${ROOT}/scripts/capture_l1.sh" "${ON_NAME}"
echo

echo "=== compare ==="
if command -v hackrf-gnss-noise-check >/dev/null 2>&1; then
  NOISE_CHECK=(hackrf-gnss-noise-check)
elif [[ -x "${ROOT}/.venv/bin/hackrf-gnss-noise-check" ]]; then
  NOISE_CHECK=("${ROOT}/.venv/bin/hackrf-gnss-noise-check")
else
  echo "error: hackrf-gnss-noise-check not found; install the package (pip install -e .)" >&2
  exit 1
fi

# Captures are positional and greedy, so all paths must precede the labels.
"${NOISE_CHECK[@]}" \
  "${OUTPUT_DIR}/${OFF_NAME}.iq" \
  "${OUTPUT_DIR}/${ON_NAME}.iq" \
  --label "biasoff" \
  --label "biason"
