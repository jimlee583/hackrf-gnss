"""Parallel FFT acquisition for GPS L1 C/A.

Implements the standard "parallel code-phase search" algorithm:

1. Take one 1 ms block of complex baseband IQ.
2. For each Doppler bin, mix the block down by ``-f_doppler``.
3. FFT of the mixed block, multiply by the conjugate FFT of the local
   PRN replica (at the same sample rate), inverse FFT.
4. The magnitude of the result is a length-``N`` correlation vs. code phase.
5. Repeat for multiple 1 ms blocks and non-coherently sum.

We report peak-to-mean ratio as a detection metric and return the peak's
Doppler bin + code phase in samples.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from .ca_codes import CA_CODE_RATE_HZ, ca_code_upsampled


@dataclass(frozen=True)
class AcquisitionConfig:
    """Configuration for :func:`acquire_prn` / :func:`acquire_all`."""

    sample_rate_sps: float
    doppler_min_hz: float = -6000.0
    doppler_max_hz: float = 6000.0
    doppler_step_hz: float = 250.0
    coherent_ms: int = 1  # coherent integration in ms (1 code period per ms)
    noncoherent_blocks: int = 10  # number of coherent blocks to sum non-coherently
    detection_threshold: float = 8.0  # peak/mean ratio required to report detection
    if_hz: float = 0.0  # residual IF after tuning; usually 0 for HackRF at exact L1

    @property
    def samples_per_code(self) -> int:
        return int(round(self.sample_rate_sps / 1000.0))

    def doppler_bins(self) -> np.ndarray:
        return np.arange(
            self.doppler_min_hz,
            self.doppler_max_hz + 0.5 * self.doppler_step_hz,
            self.doppler_step_hz,
            dtype=np.float64,
        )


@dataclass
class AcquisitionResult:
    """Result of a single-PRN acquisition search."""

    prn: int
    detected: bool
    peak_metric: float  # peak / mean of |correlation|^2
    doppler_hz: float
    code_phase_samples: int
    code_phase_chips: float
    snr_db: float  # 10*log10(peak / mean) as a rough SNR proxy
    correlation_surface: np.ndarray | None = field(default=None, repr=False)


def _prepare_replicas(
    prns: Iterable[int], samples_per_code: int, sample_rate_sps: float
) -> dict[int, np.ndarray]:
    """Precompute conjugate FFTs of the local PRN replicas."""
    replicas: dict[int, np.ndarray] = {}
    for prn in prns:
        code = ca_code_upsampled(
            prn, sample_rate_sps, num_samples=samples_per_code
        ).astype(np.complex64)
        replicas[prn] = np.conj(np.fft.fft(code))
    return replicas


def _iter_blocks(iq: np.ndarray, samples_per_code: int, num_blocks: int) -> Iterable[np.ndarray]:
    """Yield ``num_blocks`` consecutive 1-code-period blocks from ``iq``."""
    total_needed = samples_per_code * num_blocks
    if iq.size < total_needed:
        raise ValueError(
            f"need at least {total_needed} samples for {num_blocks} blocks, "
            f"got {iq.size}"
        )
    for k in range(num_blocks):
        start = k * samples_per_code
        yield iq[start : start + samples_per_code]


def acquire_prn(
    iq: np.ndarray,
    prn: int,
    config: AcquisitionConfig,
    *,
    replica_fft_conj: np.ndarray | None = None,
    keep_surface: bool = False,
) -> AcquisitionResult:
    """Search a single PRN over the configured Doppler/code-phase grid.

    Parameters
    ----------
    iq
        Complex baseband samples at ``config.sample_rate_sps``.
    prn
        Satellite PRN 1..32.
    config
        Search configuration.
    replica_fft_conj
        Optional precomputed ``conj(FFT(replica))`` for this PRN.
    keep_surface
        If True, attach the full ``(n_doppler, samples_per_code)`` non-coherent
        correlation surface to the result. This can be several MB per PRN.
    """
    n = config.samples_per_code
    if replica_fft_conj is None:
        replica_fft_conj = _prepare_replicas([prn], n, config.sample_rate_sps)[prn]

    dopplers = config.doppler_bins()
    surface = np.zeros((dopplers.size, n), dtype=np.float32)

    # Precompute per-block time vector.
    t = np.arange(n, dtype=np.float64) / config.sample_rate_sps

    blocks = list(_iter_blocks(iq, n, config.noncoherent_blocks))
    for d_idx, f_d in enumerate(dopplers):
        # Total mixer frequency = residual IF + Doppler estimate.
        mixer = np.exp(-1j * 2.0 * np.pi * (config.if_hz + f_d) * t).astype(np.complex64)
        acc = np.zeros(n, dtype=np.float32)
        for block in blocks:
            mixed = block * mixer
            corr = np.fft.ifft(np.fft.fft(mixed) * replica_fft_conj)
            acc += (corr.real ** 2 + corr.imag ** 2).astype(np.float32)
        surface[d_idx] = acc

    peak_idx = int(np.argmax(surface))
    d_peak, s_peak = np.unravel_index(peak_idx, surface.shape)
    peak = float(surface[d_peak, s_peak])
    mean = float(surface.mean()) or 1e-30
    metric = peak / mean
    snr_db = 10.0 * np.log10(metric)

    return AcquisitionResult(
        prn=prn,
        detected=metric >= config.detection_threshold,
        peak_metric=metric,
        doppler_hz=float(dopplers[d_peak]),
        code_phase_samples=int(s_peak),
        code_phase_chips=float(s_peak * CA_CODE_RATE_HZ / config.sample_rate_sps),
        snr_db=snr_db,
        correlation_surface=surface if keep_surface else None,
    )


def acquire_all(
    iq: np.ndarray,
    config: AcquisitionConfig,
    *,
    prns: Iterable[int] | None = None,
    keep_surface: bool = False,
    progress: bool = False,
) -> list[AcquisitionResult]:
    """Run acquisition over multiple PRNs and return results sorted by PRN."""
    if prns is None:
        prns = range(1, 33)
    prns = list(prns)
    n = config.samples_per_code
    replicas = _prepare_replicas(prns, n, config.sample_rate_sps)

    results: list[AcquisitionResult] = []
    for i, prn in enumerate(prns, 1):
        if progress:
            print(f"  [{i:2d}/{len(prns)}] PRN {prn:2d}", flush=True)
        results.append(
            acquire_prn(
                iq,
                prn,
                config,
                replica_fft_conj=replicas[prn],
                keep_surface=keep_surface,
            )
        )
    return results


__all__ = [
    "AcquisitionConfig",
    "AcquisitionResult",
    "acquire_all",
    "acquire_prn",
]
