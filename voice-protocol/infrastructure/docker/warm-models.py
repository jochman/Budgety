#!/usr/bin/env python
"""Download and load AI models before a worker starts consuming tasks.

Run as a Kubernetes initContainer, a Compose one-shot service, or by hand after
changing WHISPER_MODEL. Without it the first meeting of a fresh pod pays for a
multi-gigabyte download while a user watches a progress bar.

    WORKER_ROLE=transcription python /usr/local/bin/warm-models.py

Exits non-zero when a model the role needs cannot be loaded, so a failed pull
surfaces at rollout instead of mid-pipeline.
"""

from __future__ import annotations

import os
import sys
import time

ROLES = {"transcription", "diarization", "all"}


def main() -> int:
    role = os.environ.get("WORKER_ROLE", "all")
    if role not in ROLES:
        print(f"[warm] role {role!r} needs no models")
        return 0

    failures: list[str] = []

    if role in {"transcription", "all"}:
        failures += _warm("transcription", _warm_transcription)
    if role in {"diarization", "all"}:
        failures += _warm("diarization", _warm_diarization)

    if failures:
        print(f"[warm] failed: {', '.join(failures)}", file=sys.stderr)
        return 1
    return 0


def _warm(name: str, fn) -> list[str]:
    started = time.perf_counter()
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        print(f"[warm] {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return [name]
    print(f"[warm] {name} ready in {time.perf_counter() - started:.1f}s")
    return []


def _warm_transcription() -> None:
    from app.ai.transcription import load_model

    load_model()


def _warm_diarization() -> None:
    from app.ai.diarization import load_pipeline

    load_pipeline()


if __name__ == "__main__":
    raise SystemExit(main())
