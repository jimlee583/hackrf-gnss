"""Phase 2 CLI: compare noise statistics across capture conditions.

Prefer capturing the bias A/B at LNA 40 / VGA 40 (see
``scripts/noise_bias_test.sh``) so antenna noise clears the quantization
floor. Typical use::

    hackrf-gnss-noise-check data/biasoff_5s.iq data/biason_5s.iq \\
        --label "biasoff" --label "biason"

All capture paths must come before the ``--label`` flags, since ``captures``
is a greedy positional argument.

Reports RMS, peak, and mean spectral power for each capture. If the active
antenna and bias are working, ``biason`` should show a clear RMS /
spectrum rise vs ``biasoff``. GPS itself remains below the noise
floor and will NOT appear as a spectral peak.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

from ..io import read_iq_cs8, read_metadata


def _rms(iq: np.ndarray) -> float:
    # HackRF has a fixed I/Q offset of ~3 LSB that swamps the noise term at
    # low gain, so measure power about the mean rather than about zero.
    ac = iq - iq.mean()
    return float(np.sqrt(np.mean(ac.real.astype(np.float64) ** 2 + ac.imag.astype(np.float64) ** 2)))


def _peak(iq: np.ndarray) -> float:
    return float(np.max(np.abs(iq)))


def _mean_psd_dbfs(iq: np.ndarray, fft_size: int = 8192) -> float:
    """Mean spectral power (dB relative to a full-scale ±127 int8 sample)."""
    if iq.size < fft_size:
        return float("nan")
    trimmed = iq[: (iq.size // fft_size) * fft_size]
    frames = trimmed.reshape(-1, fft_size)
    # Drop each frame's DC term so the offset does not pile into the centre bin.
    frames = frames - frames.mean(axis=1, keepdims=True)
    window = np.hanning(fft_size).astype(np.float32)
    frames = frames * window
    spec = np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)
    power = (spec.real ** 2 + spec.imag ** 2).mean(axis=0)
    mean_power = float(power.mean()) or 1e-30
    return 10.0 * math.log10(mean_power)


def _analyze(path: Path, max_samples: int) -> dict[str, float | str | None]:
    iq = read_iq_cs8(path, max_samples=max_samples)
    try:
        meta = read_metadata(path)
        rate = meta.sample_rate_sps
        bias = meta.bias_enabled
        lna = meta.lna_db
        vga = meta.vga_db
    except FileNotFoundError:
        rate = float("nan")
        bias = None
        lna = None
        vga = None

    return {
        "path": str(path),
        "samples": int(iq.size),
        "rate_sps": rate,
        "bias": bias,
        "lna_db": lna,
        "vga_db": vga,
        "rms": _rms(iq),
        "peak": _peak(iq),
        "mean_psd_db": _mean_psd_dbfs(iq),
    }


def _print_report(rows: list[tuple[str, dict[str, float | str | None]]]) -> None:
    header = (
        f"{'label':<22s}  {'samples':>10s}  {'RMS':>8s}  {'peak':>5s}  "
        f"{'PSD(dB)':>8s}  {'bias':>4s}  {'LNA':>3s}  {'VGA':>3s}"
    )
    print(header)
    print("-" * len(header))
    for label, r in rows:
        bias = "-" if r["bias"] is None else ("on" if r["bias"] else "off")
        lna = "-" if r["lna_db"] is None else f"{int(r['lna_db']):d}"
        vga = "-" if r["vga_db"] is None else f"{int(r['vga_db']):d}"
        print(
            f"{label:<22s}  {r['samples']:>10d}  {r['rms']:>8.2f}  "
            f"{r['peak']:>5.0f}  {r['mean_psd_db']:>8.2f}  "
            f"{bias:>4s}  {lna:>3s}  {vga:>3s}"
        )

    if len(rows) >= 2:
        base_label, base = rows[0]
        print()
        print(f"deltas vs '{base_label}':")
        for label, r in rows[1:]:
            d_rms = 20.0 * math.log10((r["rms"] or 1e-30) / (base["rms"] or 1e-30))
            d_psd = float(r["mean_psd_db"]) - float(base["mean_psd_db"])
            print(f"  {label:<22s}  ΔRMS = {d_rms:+.2f} dB   ΔPSD = {d_psd:+.2f} dB")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hackrf-gnss-noise-check",
        description="Compare noise statistics between HackRF captures.",
    )
    p.add_argument(
        "captures",
        nargs="+",
        help="Paths to .iq/.cs8 files. Pair with --label (repeat).",
    )
    p.add_argument(
        "--label",
        action="append",
        default=None,
        help="Human label for each capture, in the same order. Defaults to filename.",
    )
    p.add_argument(
        "--max-samples",
        type=int,
        default=2_000_000,
        help="Max complex samples to read from each file (default: 2,000,000 ≈ 1 s at 2 Msps).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    labels = args.label or [Path(p).stem for p in args.captures]
    if len(labels) != len(args.captures):
        print("error: number of --label values must match number of captures", file=sys.stderr)
        return 2

    rows: list[tuple[str, dict[str, float | str | None]]] = []
    for label, path in zip(labels, args.captures):
        rows.append((label, _analyze(Path(path), args.max_samples)))
    _print_report(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
