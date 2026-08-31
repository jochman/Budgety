"""Versioned API router (`/api/v1`)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import analysis, auth, exports, meetings, speakers, transcript, uploads, workspaces

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(meetings.router)
api_router.include_router(uploads.router)
api_router.include_router(uploads.upload_router)
api_router.include_router(transcript.router)
api_router.include_router(speakers.router)
api_router.include_router(analysis.router)
api_router.include_router(exports.router)
