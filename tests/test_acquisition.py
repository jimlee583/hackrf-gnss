"""End-to-end acquisition test on a synthesized GPS signal.

Builds a noisy baseband signal containing PRN 5 at a known code phase and
Doppler, runs the acquisition search, and checks that it recovers those
parameters within a reasonable tolerance.
"""

from __future__ import annotations

import numpy as np

from hackrf_gnss.acquisition import AcquisitionConfig, acquire_all, acquire_prn
from hackrf_gnss.ca_codes import CA_CODE_RATE_HZ, ca_code_upsampled


def _synth_signal(
    prn: int,
    sample_rate: float,
    duration_ms: int,
    doppler_hz: float,
    code_phase_chips: float,
    snr_db: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Produce a complex baseband signal with a single strong satellite."""
    n_per_ms = int(round(sample_rate / 1000.0))
    n = n_per_ms * duration_ms
    # 1 ms code, repeated with the desired code-phase offset.
    code_1ms = ca_code_upsampled(
        prn, sample_rate, num_samples=n_per_ms, code_phase_offset_chips=code_phase_chips
    ).astype(np.complex64)
    code = np.tile(code_1ms, duration_ms)

    t = np.arange(n, dtype=np.float64) / sample_rate
    carrier = np.exp(1j * 2 * np.pi * doppler_hz * t).astype(np.complex64)

    signal = (code * carrier).astype(np.complex64)

    # Add complex AWGN at the requested SNR (defined per code period).
    linear_snr = 10.0 ** (snr_db / 10.0)
    signal_power = float(np.mean(np.abs(signal) ** 2))
    noise_power = signal_power / linear_snr
    sigma = np.sqrt(noise_power / 2.0)
    noise = (
        rng.standard_normal(n).astype(np.float32)
        + 1j * rng.standard_normal(n).astype(np.float32)
    ) * sigma

    return (signal + noise).astype(np.complex64)


def test_acquire_recovers_known_prn() -> None:
    rng = np.random.default_rng(seed=1234)
    fs = 2_000_000.0
    truth_prn = 5
    truth_doppler = 1500.0
    truth_code_phase_chips = 400.5
    iq = _synth_signal(
        prn=truth_prn,
        sample_rate=fs,
        duration_ms=20,
        doppler_hz=truth_doppler,
        code_phase_chips=truth_code_phase_chips,
        snr_db=-10.0,  # well below noise, like a real GPS signal
        rng=rng,
    )
    cfg = AcquisitionConfig(
        sample_rate_sps=fs,
        doppler_min_hz=-5000.0,
        doppler_max_hz=+5000.0,
        doppler_step_hz=250.0,
        noncoherent_blocks=10,
        detection_threshold=8.0,
    )
    res = acquire_prn(iq, truth_prn, cfg)
    assert res.detected, f"expected detection, got metric {res.peak_metric:.2f}"
    # Doppler within one bin.
    assert abs(res.doppler_hz - truth_doppler) <= cfg.doppler_step_hz
    # The parallel FFT search returns the *delay of the local replica* that
    # aligns it with the received signal, so the reported code phase is the
    # negative (mod 1023) of the offset applied when synthesizing the signal.
    # Parallel-search resolution ~ 1 sample = ~0.5 chips at 2 Msps; allow a
    # few-chip tolerance to cover interpolation rounding + noise perturbation.
    expected = (-truth_code_phase_chips) % 1023.0
    delta = abs(((res.code_phase_chips - expected + 511.5) % 1023.0) - 511.5)
    assert delta <= 3.0, (
        f"code phase off by {delta:.2f} chips "
        f"(got {res.code_phase_chips:.2f}, expected {expected:.2f})"
    )


def test_acquire_all_rejects_absent_prn() -> None:
    rng = np.random.default_rng(seed=42)
    fs = 2_000_000.0
    iq = _synth_signal(
        prn=7,
        sample_rate=fs,
        duration_ms=10,
        doppler_hz=-2000.0,
        code_phase_chips=100.0,
        snr_db=-10.0,
        rng=rng,
    )
    cfg = AcquisitionConfig(
        sample_rate_sps=fs,
        doppler_min_hz=-3000.0,
        doppler_max_hz=+3000.0,
        doppler_step_hz=250.0,
        noncoherent_blocks=10,
        detection_threshold=8.0,
    )
    # Search a small subset that includes both the true PRN and some absent ones.
    results = acquire_all(iq, cfg, prns=[3, 7, 12, 20])
    by_prn = {r.prn: r for r in results}
    assert by_prn[7].detected
    # At most one detection expected (PRN 7).
    detected = [r.prn for r in results if r.detected]
    assert detected == [7], f"unexpected detections: {detected}"
