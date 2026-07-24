"""HackRF GNSS receiver: capture, C/A codes, acquisition, and plots.

This package provides an offline GPS L1 C/A processing chain intended for use
with a HackRF One capturing IQ at 1575.42 MHz through a u-blox ANN-MB5 active
antenna (bias-tee on, 3.3 V / typ. 17 mA).

Modules
-------
io           : Read/write HackRF ``int8`` interleaved IQ files with metadata sidecars.
ca_codes     : Generate GPS L1 C/A PRN codes (PRN 1..32) via G1/G2 LFSRs.
acquisition  : Parallel FFT code-phase / Doppler / PRN acquisition search.
plots        : Acquisition summary and correlation surface plots.
"""

from __future__ import annotations

__version__ = "0.1.0"

# GPS L1 C/A constants (see IS-GPS-200)
GPS_L1_HZ: float = 1_575_420_000.0
CA_CODE_CHIPS: int = 1023
CA_CODE_RATE_HZ: float = 1_023_000.0
CA_CODE_PERIOD_S: float = CA_CODE_CHIPS / CA_CODE_RATE_HZ  # 1 ms
NAV_BIT_RATE_HZ: float = 50.0

__all__ = [
    "GPS_L1_HZ",
    "CA_CODE_CHIPS",
    "CA_CODE_RATE_HZ",
    "CA_CODE_PERIOD_S",
    "NAV_BIT_RATE_HZ",
    "__version__",
]
