"""HackRF IQ file I/O.

HackRF writes interleaved 8-bit signed integers: I0, Q0, I1, Q1, ...
Each capture is paired with a JSON metadata sidecar (``<name>.iq.json``) that
records center frequency, sample rate, gains, bias, clock source, timestamps.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import numpy as np


@dataclass
class CaptureMetadata:
    """Metadata describing a single HackRF IQ capture.

    All fields are populated by ``scripts/capture_l1.sh`` and read back by
    downstream noise-check / acquisition tools.
    """

    center_hz: float
    sample_rate_sps: float
    duration_s: float
    bytes_per_sample: int = 2  # int8 I + int8 Q
    format: str = "cs8"  # complex signed 8-bit, interleaved
    lna_db: int | None = None
    vga_db: int | None = None
    amp_enabled: bool = False
    bias_enabled: bool = False
    antenna: str | None = None
    clock: str = "internal"  # or "external-tcxo", "external-gpsdo", ...
    utc_start: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    location: str | None = None
    notes: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> "CaptureMetadata":
        data = json.loads(text)
        return cls(**data)


def sidecar_path(iq_path: str | Path) -> Path:
    """Return the ``.iq.json`` sidecar path next to an IQ capture."""
    p = Path(iq_path)
    # Support both foo.iq -> foo.iq.json and foo.cs8 -> foo.cs8.json
    return p.with_suffix(p.suffix + ".json")


def write_metadata(iq_path: str | Path, meta: CaptureMetadata) -> Path:
    out = sidecar_path(iq_path)
    out.write_text(meta.to_json())
    return out


def read_metadata(iq_path: str | Path) -> CaptureMetadata:
    return CaptureMetadata.from_json(sidecar_path(iq_path).read_text())


def read_iq_cs8(
    path: str | Path,
    *,
    max_samples: int | None = None,
    offset_samples: int = 0,
) -> np.ndarray:
    """Read HackRF ``cs8`` (int8 interleaved I/Q) into a complex64 array.

    Parameters
    ----------
    path
        Path to the ``.iq``/``.cs8`` file.
    max_samples
        Maximum number of complex samples to return. ``None`` reads to EOF.
    offset_samples
        Number of complex samples to skip from the start.

    Returns
    -------
    np.ndarray
        1-D ``complex64`` array. Values are the raw int8 codes cast to float
        (no /128 normalization); scale downstream if needed.
    """
    p = Path(path)
    # Each complex sample is 2 bytes (I int8, Q int8).
    byte_offset = offset_samples * 2
    count = -1 if max_samples is None else max_samples * 2
    raw = np.fromfile(p, dtype=np.int8, count=count, offset=byte_offset)
    if raw.size % 2 != 0:
        raw = raw[:-1]
    iq = raw.astype(np.float32).view()
    # Reshape to (N, 2) then interpret as complex64.
    iq = iq.reshape(-1, 2)
    return (iq[:, 0] + 1j * iq[:, 1]).astype(np.complex64)


def iter_iq_cs8(
    path: str | Path,
    *,
    chunk_samples: int,
    max_samples: int | None = None,
) -> Iterator[np.ndarray]:
    """Yield successive ``complex64`` chunks from a ``cs8`` file.

    Useful for streaming through long captures without loading all into RAM.
    """
    p = Path(path)
    remaining = max_samples
    with p.open("rb") as fh:
        while True:
            n = chunk_samples if remaining is None else min(chunk_samples, remaining)
            if n is not None and n <= 0:
                return
            raw = np.fromfile(fh, dtype=np.int8, count=n * 2)
            if raw.size < 2:
                return
            if raw.size % 2 != 0:
                raw = raw[:-1]
            iq = raw.astype(np.float32).reshape(-1, 2)
            yield (iq[:, 0] + 1j * iq[:, 1]).astype(np.complex64)
            if remaining is not None:
                remaining -= raw.size // 2
                if remaining <= 0:
                    return


__all__ = [
    "CaptureMetadata",
    "iter_iq_cs8",
    "read_iq_cs8",
    "read_metadata",
    "sidecar_path",
    "write_metadata",
]
