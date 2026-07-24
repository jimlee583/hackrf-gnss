"""Unit tests for GPS L1 C/A PRN generation.

Two properties are checked:

1. The first 10 chips of PRN 1..10 match the "octal first-10-chips" values
   published in IS-GPS-200 (table 3-Ia). These are the canonical reference
   values used by essentially every SDR implementation.
2. Autocorrelation and cross-correlation are consistent with GPS C/A
   properties: the on-peak autocorrelation is 1023, off-peak is at most 65,
   and cross-correlation peaks stay well below the autocorrelation peak.
"""

from __future__ import annotations

import numpy as np
import pytest

from hackrf_gnss.ca_codes import CA_CODE_CHIPS, all_prns, ca_code, ca_code_upsampled


# IS-GPS-200 table 3-Ia: octal representation of the first 10 chips (MSB first,
# taken as 0/1 not bipolar). Values for PRN 1..10 shown in the ICD.
_FIRST_10_OCTAL = {
    1: 0o1440,
    2: 0o1620,
    3: 0o1710,
    4: 0o1744,
    5: 0o1133,
    6: 0o1455,
    7: 0o1131,
    8: 0o1454,
    9: 0o1626,
    10: 0o1504,
}


def _bipolar_to_bit(chip: int) -> int:
    """Map bipolar +1/-1 back to logical 0/1 (matches ICD sign convention)."""
    return 0 if chip == 1 else 1


@pytest.mark.parametrize("prn,octal", sorted(_FIRST_10_OCTAL.items()))
def test_first_10_chips_match_ic_gps_200(prn: int, octal: int) -> None:
    code = ca_code(prn)
    bits = [_bipolar_to_bit(int(c)) for c in code[:10]]
    # Octal in the ICD is bit1|bit2|...|bit10 written MSB-first.
    # Bit 1 (leftmost) is chip index 0 in our array.
    value = 0
    for b in bits:
        value = (value << 1) | b
    assert value == octal, (
        f"PRN {prn}: first 10 chips are {bits}, "
        f"encoded {value:04o}, expected {octal:04o}"
    )


@pytest.mark.parametrize("prn", list(all_prns()))
def test_length_and_bipolar(prn: int) -> None:
    code = ca_code(prn)
    assert code.shape == (CA_CODE_CHIPS,)
    unique = set(int(x) for x in np.unique(code))
    assert unique == {-1, 1}, f"PRN {prn}: expected bipolar +/-1, got {unique}"


@pytest.mark.parametrize("prn", [1, 5, 15, 22, 32])
def test_autocorrelation_peak(prn: int) -> None:
    code = ca_code(prn).astype(np.float64)
    # Circular autocorrelation via FFT.
    F = np.fft.fft(code)
    acorr = np.fft.ifft(F * np.conj(F)).real
    assert acorr[0] == pytest.approx(CA_CODE_CHIPS)
    # Off-peak values are one of {-1, 63, -65} for perfect Gold codes,
    # so magnitude never exceeds 65.
    off_peak_max = float(np.max(np.abs(acorr[1:])))
    assert off_peak_max <= 65.0 + 1e-6, f"PRN {prn}: off-peak {off_peak_max}"


def test_cross_correlation_low_between_prns() -> None:
    a = ca_code(5).astype(np.float64)
    b = ca_code(17).astype(np.float64)
    ccorr = np.fft.ifft(np.fft.fft(a) * np.conj(np.fft.fft(b))).real
    # Same 3-valued property applies to Gold code cross-correlation.
    assert float(np.max(np.abs(ccorr))) <= 65.0 + 1e-6


def test_upsampled_length_and_values() -> None:
    fs = 2_000_000.0
    code = ca_code_upsampled(1, fs)
    # 1 ms at 2 Msps = 2000 samples
    assert code.shape == (2000,)
    assert set(np.unique(code).tolist()) == {-1.0, 1.0}


def test_upsampled_offset_shifts_phase() -> None:
    fs = 2_000_000.0
    base = ca_code_upsampled(1, fs)
    shifted = ca_code_upsampled(1, fs, code_phase_offset_chips=1023 / 2)
    assert not np.array_equal(base, shifted)
