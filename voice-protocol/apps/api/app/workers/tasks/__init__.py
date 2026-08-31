"""Celery task modules.

Importing this package registers every stage task. Individual worker roles can
still restrict themselves to a subset of queues at runtime.
"""

from app.workers.tasks import analysis, diarization, maintenance, media, transcription

__all__ = ["analysis", "diarization", "maintenance", "media", "transcription"]
