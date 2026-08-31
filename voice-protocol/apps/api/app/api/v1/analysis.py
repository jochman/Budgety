"""Meeting analysis, decisions, action items, risks and open questions."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSession, MeetingDep
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import ActionItem, Decision, MeetingAnalysis, OpenQuestion, Risk, Speaker
from app.schemas.common import OkResponse
from app.schemas.meeting import (
    ActionItemCreate,
    ActionItemOut,
    ActionItemUpdate,
    AnalysisOut,
    DecisionOut,
    OpenQuestionOut,
    RiskOut,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/meetings", tags=["analysis"])


async def _speaker_names(session: AsyncSession, meeting_id: uuid.UUID) -> dict[uuid.UUID, str]:
    speakers = (
        (await session.execute(select(Speaker).where(Speaker.meeting_id == meeting_id)))
        .scalars()
        .all()
    )
    return {speaker.id: speaker.display_name or speaker.diarization_label for speaker in speakers}


def _action_out(item: ActionItem, names: dict[uuid.UUID, str]) -> ActionItemOut:
    payload = ActionItemOut.model_validate(item)
    payload.owner_name = (
        names.get(item.owner_speaker_id) if item.owner_speaker_id else item.owner_text
    )
    return payload


@router.get("/{meeting_id}/analysis", response_model=AnalysisOut)
async def get_analysis(access: MeetingDep, session: DbSession) -> AnalysisOut:
    meeting = access.meeting
    analysis = (
        await session.execute(
            select(MeetingAnalysis).where(MeetingAnalysis.meeting_id == meeting.id)
        )
    ).scalar_one_or_none()
    if analysis is None:
        raise NotFoundError("This meeting has not been analysed yet.")

    names = await _speaker_names(session, meeting.id)
    decisions = (
        (
            await session.execute(
                select(Decision)
                .where(Decision.meeting_id == meeting.id)
                .order_by(Decision.timestamp_seconds.nulls_last(), Decision.created_at)
            )
        )
        .scalars()
        .all()
    )
    actions = (
        (
            await session.execute(
                select(ActionItem)
                .where(ActionItem.meeting_id == meeting.id)
                .order_by(ActionItem.timestamp_seconds.nulls_last(), ActionItem.created_at)
            )
        )
        .scalars()
        .all()
    )
    risks = (
        (await session.execute(select(Risk).where(Risk.meeting_id == meeting.id))).scalars().all()
    )
    questions = (
        (await session.execute(select(OpenQuestion).where(OpenQuestion.meeting_id == meeting.id)))
        .scalars()
        .all()
    )

    payload = AnalysisOut.model_validate(analysis)
    payload.decisions = [DecisionOut.model_validate(item) for item in decisions]
    payload.action_items = [_action_out(item, names) for item in actions]
    payload.risks = [RiskOut.model_validate(item) for item in risks]
    payload.open_questions = [OpenQuestionOut.model_validate(item) for item in questions]
    return payload


@router.get("/{meeting_id}/action-items", response_model=list[ActionItemOut])
async def list_action_items(access: MeetingDep, session: DbSession) -> list[ActionItemOut]:
    names = await _speaker_names(session, access.meeting.id)
    items = (
        (
            await session.execute(
                select(ActionItem)
                .where(ActionItem.meeting_id == access.meeting.id)
                .order_by(ActionItem.timestamp_seconds.nulls_last(), ActionItem.created_at)
            )
        )
        .scalars()
        .all()
    )
    return [_action_out(item, names) for item in items]


@router.post("/{meeting_id}/action-items", response_model=ActionItemOut, status_code=201)
async def create_action_item(
    access: MeetingDep, payload: ActionItemCreate, session: DbSession
) -> ActionItemOut:
    item = ActionItem(
        meeting_id=access.meeting.id,
        description=payload.description.strip(),
        owner_speaker_id=payload.owner_speaker_id,
        owner_text=payload.owner_text,
        due_date=payload.due_date,
        status=payload.status.value,
        timestamp_seconds=payload.timestamp_seconds,
        is_explicit=True,
        edited_by_user=True,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    names = await _speaker_names(session, access.meeting.id)
    return _action_out(item, names)


@router.patch("/{meeting_id}/action-items/{item_id}", response_model=ActionItemOut)
async def update_action_item(
    access: MeetingDep, item_id: uuid.UUID, payload: ActionItemUpdate, session: DbSession
) -> ActionItemOut:
    item = (
        await session.execute(
            select(ActionItem).where(
                ActionItem.id == item_id, ActionItem.meeting_id == access.meeting.id
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Action item not found.")

    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        data["status"] = data["status"].value
    if "owner_speaker_id" in data and data["owner_speaker_id"] is not None:
        speaker = (
            await session.execute(
                select(Speaker).where(
                    Speaker.id == data["owner_speaker_id"],
                    Speaker.meeting_id == access.meeting.id,
                )
            )
        ).scalar_one_or_none()
        if speaker is None:
            raise NotFoundError("Speaker not found in this meeting.")
        data["owner_text"] = None
    for field, value in data.items():
        setattr(item, field, value)
    # Hand-edited items survive future regenerations.
    item.edited_by_user = True
    await session.commit()
    await session.refresh(item)
    names = await _speaker_names(session, access.meeting.id)
    return _action_out(item, names)


@router.delete("/{meeting_id}/action-items/{item_id}", response_model=OkResponse)
async def delete_action_item(
    access: MeetingDep, item_id: uuid.UUID, session: DbSession
) -> OkResponse:
    item = (
        await session.execute(
            select(ActionItem).where(
                ActionItem.id == item_id, ActionItem.meeting_id == access.meeting.id
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Action item not found.")
    await session.delete(item)
    await session.commit()
    return OkResponse()


@router.get("/{meeting_id}/decisions", response_model=list[DecisionOut])
async def list_decisions(access: MeetingDep, session: DbSession) -> list[DecisionOut]:
    decisions = (
        (
            await session.execute(
                select(Decision)
                .where(Decision.meeting_id == access.meeting.id)
                .order_by(Decision.timestamp_seconds.nulls_last())
            )
        )
        .scalars()
        .all()
    )
    return [DecisionOut.model_validate(item) for item in decisions]
