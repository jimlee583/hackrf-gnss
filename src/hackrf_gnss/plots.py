"""Acquisition detection table and correlation plots (Phase 5: MVP exit)."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np

from .acquisition import AcquisitionConfig, AcquisitionResult


def format_detection_table(results: Iterable[AcquisitionResult]) -> str:
    """Return a human-readable table of acquisition results."""
    results = list(results)
    header = (
        f"{'PRN':>3s}  {'DET':>3s}  {'metric':>8s}  {'SNR(dB)':>8s}  "
        f"{'Doppler(Hz)':>11s}  {'code_phase(chips)':>17s}"
    )
    lines = [header, "-" * len(header)]
    for r in sorted(results, key=lambda r: r.prn):
        lines.append(
            f"{r.prn:>3d}  {'YES' if r.detected else ' no':>3s}  "
            f"{r.peak_metric:>8.2f}  {r.snr_db:>8.2f}  "
            f"{r.doppler_hz:>11.1f}  {r.code_phase_chips:>17.2f}"
        )
    return "\n".join(lines)


def plot_detection_summary(
    results: Iterable[AcquisitionResult],
    config: AcquisitionConfig,
    out_path: str | Path,
    *,
    title: str | None = None,
) -> Path:
    """Bar chart of peak metric per PRN, colored by detection.

    Also annotates detected PRNs with their Doppler estimate.
    """
    import matplotlib.pyplot as plt

    results = sorted(list(results), key=lambda r: r.prn)
    prns = [r.prn for r in results]
    metrics = [r.peak_metric for r in results]
    colors = ["tab:green" if r.detected else "tab:gray" for r in results]

    fig, ax = plt.subplots(figsize=(10, 4.5))
    bars = ax.bar(prns, metrics, color=colors, edgecolor="black", linewidth=0.4)
    ax.axhline(
        config.detection_threshold,
        color="tab:red",
        linestyle="--",
        linewidth=1,
        label=f"threshold = {config.detection_threshold:g}",
    )
    ax.set_xlabel("PRN")
    ax.set_ylabel("peak / mean of |correlation|²")
    ax.set_title(title or "GPS L1 C/A acquisition — peak-to-mean by PRN")
    ax.set_xticks(prns)
    ax.set_xticklabels([str(p) for p in prns], fontsize=8)
    ax.legend(loc="upper right")
    ax.grid(axis="y", linestyle=":", alpha=0.6)

    for bar, r in zip(bars, results):
        if r.detected:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                f"{r.doppler_hz:+.0f} Hz",
                ha="center",
                va="bottom",
                fontsize=7,
                rotation=90,
            )

    fig.tight_layout()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_correlation_surface(
    result: AcquisitionResult,
    config: AcquisitionConfig,
    out_path: str | Path,
) -> Path:
    """Plot the (Doppler, code-phase) correlation surface for one PRN.

    Requires ``result.correlation_surface`` to be populated (pass
    ``keep_surface=True`` to :func:`acquire_prn`).
    """
    import matplotlib.pyplot as plt

    if result.correlation_surface is None:
        raise ValueError(
            "AcquisitionResult has no correlation_surface; "
            "call acquire_prn(..., keep_surface=True) first"
        )
    surface = result.correlation_surface
    dopplers = config.doppler_bins()
    n = surface.shape[1]
    code_phase_chips = np.arange(n) * (1023.0 / n)

    fig, ax = plt.subplots(figsize=(9, 4.5))
    extent = [code_phase_chips[0], code_phase_chips[-1], dopplers[-1], dopplers[0]]
    im = ax.imshow(
        surface,
        aspect="auto",
        origin="upper",
        extent=extent,
        cmap="viridis",
    )
    ax.set_xlabel("code phase (chips)")
    ax.set_ylabel("Doppler (Hz)")
    ax.set_title(
        f"PRN {result.prn} — metric {result.peak_metric:.1f} "
        f"({'DETECTED' if result.detected else 'no detection'})"
    )
    ax.plot(
        [result.code_phase_chips],
        [result.doppler_hz],
        marker="+",
        color="red",
        markersize=14,
        markeredgewidth=1.6,
    )
    fig.colorbar(im, ax=ax, label="|correlation|² (arb.)")
    fig.tight_layout()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


__all__ = [
    "format_detection_table",
    "plot_correlation_surface",
    "plot_detection_summary",
]
