"""Phase 4/5 CLI: run acquisition over an IQ capture and produce plots.

Example::

    hackrf-gnss-acquire data/l1_capture.iq \\
        --doppler-range 6000 --doppler-step 250 --noncoherent 10 \\
        --plots-dir figures/ --save-top 3

By default a bar-chart of peak-to-mean by PRN is written to
``figures/<capture>_summary.png`` and a text detection table is printed.
``--save-top N`` also renders correlation surfaces for the top N PRNs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from ..acquisition import AcquisitionConfig, acquire_all
from ..io import read_iq_cs8, read_metadata
from ..plots import format_detection_table, plot_correlation_surface, plot_detection_summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hackrf-gnss-acquire",
        description="Run GPS L1 C/A acquisition on a HackRF IQ capture.",
    )
    p.add_argument("capture", help="Path to .iq/.cs8 capture (cs8 interleaved int8 IQ).")
    p.add_argument(
        "--sample-rate",
        type=float,
        default=None,
        help="Sample rate in Hz. Defaults to the value in the .json sidecar.",
    )
    p.add_argument(
        "--doppler-range",
        type=float,
        default=6000.0,
        help="Doppler search half-range in Hz (default: 6000).",
    )
    p.add_argument(
        "--doppler-step",
        type=float,
        default=250.0,
        help="Doppler step in Hz (default: 250).",
    )
    p.add_argument(
        "--coherent-ms",
        type=int,
        default=1,
        help="Coherent integration in ms per block (default: 1).",
    )
    p.add_argument(
        "--noncoherent",
        type=int,
        default=10,
        help="Non-coherent 1 ms blocks to sum (default: 10).",
    )
    p.add_argument(
        "--threshold",
        type=float,
        default=8.0,
        help="Peak/mean detection threshold (default: 8.0).",
    )
    p.add_argument(
        "--prns",
        type=str,
        default="1-32",
        help="PRNs to search: '1-32' or comma list like '1,3,5' (default: 1-32).",
    )
    p.add_argument(
        "--plots-dir",
        type=str,
        default="figures",
        help="Directory to write plots into (default: figures).",
    )
    p.add_argument(
        "--save-top",
        type=int,
        default=0,
        help="Save correlation-surface plots for the top-N PRNs by metric (default: 0).",
    )
    return p


def _parse_prns(spec: str) -> list[int]:
    if "-" in spec and "," not in spec:
        lo, hi = spec.split("-")
        return list(range(int(lo), int(hi) + 1))
    return [int(x) for x in spec.split(",") if x.strip()]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    capture = Path(args.capture)

    sample_rate = args.sample_rate
    if sample_rate is None:
        try:
            sample_rate = read_metadata(capture).sample_rate_sps
        except FileNotFoundError:
            print(
                f"error: could not read sidecar {capture}.json; pass --sample-rate",
                file=sys.stderr,
            )
            return 2

    config = AcquisitionConfig(
        sample_rate_sps=sample_rate,
        doppler_min_hz=-abs(args.doppler_range),
        doppler_max_hz=+abs(args.doppler_range),
        doppler_step_hz=args.doppler_step,
        coherent_ms=args.coherent_ms,
        noncoherent_blocks=args.noncoherent,
        detection_threshold=args.threshold,
    )

    # Read only what we need: coherent_ms * noncoherent 1 ms blocks worth of samples,
    # plus a small margin.
    needed = config.samples_per_code * config.noncoherent_blocks + 2 * config.samples_per_code
    iq = read_iq_cs8(capture, max_samples=needed)
    if iq.size < needed:
        print(
            f"warning: capture has {iq.size} samples; needed {needed} for "
            f"{config.noncoherent_blocks} ms of integration",
            file=sys.stderr,
        )

    prns = _parse_prns(args.prns)
    keep_surface = args.save_top > 0
    print(
        f"acquiring PRNs {prns[0]}..{prns[-1]} @ {sample_rate:.0f} sps, "
        f"±{args.doppler_range:g} Hz / {args.doppler_step:g} Hz, "
        f"{config.noncoherent_blocks} ms non-coherent"
    )
    results = acquire_all(iq, config, prns=prns, keep_surface=keep_surface, progress=True)

    print()
    print(format_detection_table(results))
    print()
    detected = [r for r in results if r.detected]
    print(f"detections: {len(detected)}/{len(results)}")

    plots_dir = Path(args.plots_dir)
    plots_dir.mkdir(parents=True, exist_ok=True)
    summary = plot_detection_summary(
        results,
        config,
        plots_dir / f"{capture.stem}_summary.png",
        title=f"{capture.name} — {sample_rate/1e6:.1f} Msps",
    )
    print(f"summary plot: {summary}")

    if args.save_top > 0:
        top = sorted(results, key=lambda r: r.peak_metric, reverse=True)[: args.save_top]
        for r in top:
            out = plots_dir / f"{capture.stem}_prn{r.prn:02d}_surface.png"
            plot_correlation_surface(r, config, out)
            print(f"surface plot PRN {r.prn}: {out}")

    return 0 if detected else 1


if __name__ == "__main__":
    raise SystemExit(main())
