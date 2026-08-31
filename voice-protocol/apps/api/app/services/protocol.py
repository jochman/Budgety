"""Deterministic protocol (minutes) rendering from the structured record.

Used as the reliable baseline and as the fallback when prose rendering by the
LLM fails; it never introduces content that is not in the structured record.
"""

from __future__ import annotations

from datetime import datetime

from app.domain.timeline import format_duration, format_timestamp
from app.llm.schemas import MeetingAnalysisOutput


def render_protocol_markdown(
    analysis: MeetingAnalysisOutput,
    *,
    title: str,
    meeting_date: datetime | None = None,
    duration_seconds: float | None = None,
    participants: list[str] | None = None,
) -> str:
    lines: list[str] = [f"# {analysis.title or title}", ""]
    meta: list[str] = []
    if meeting_date:
        meta.append(f"**Date:** {meeting_date.strftime('%Y-%m-%d %H:%M')}")
    if duration_seconds:
        meta.append(f"**Duration:** {format_duration(duration_seconds)}")
    names = participants or [participant.name for participant in analysis.participants]
    if names:
        meta.append(f"**Participants:** {', '.join(names)}")
    if meta:
        lines += ["  •  ".join(meta), ""]

    if analysis.executive_summary:
        lines += ["## Executive summary", "", analysis.executive_summary, ""]
    if analysis.summary:
        lines += ["## Summary", "", analysis.summary, ""]

    if analysis.topics:
        lines += ["## Discussion", ""]
        for topic in analysis.topics:
            stamps = " ".join(f"`{format_timestamp(value)}`" for value in topic.timestamps[:5])
            lines.append(f"### {topic.title} {stamps}".rstrip())
            if topic.summary:
                lines += ["", topic.summary]
            lines.append("")

    if analysis.decisions:
        lines += ["## Decisions", ""]
        for decision in analysis.decisions:
            suffix = (
                f" _(source {format_timestamp(decision.timestamp_seconds)})_"
                if decision.timestamp_seconds is not None
                else ""
            )
            inferred = "" if decision.is_explicit else " _(inferred)_"
            lines.append(f"- {decision.text}{inferred}{suffix}")
        lines.append("")

    if analysis.action_items:
        lines += [
            "## Action items",
            "",
            "| Owner | Action | Due | Source |",
            "| --- | --- | --- | --- |",
        ]
        for item in analysis.action_items:
            owner = item.owner_name or "—"
            due = item.due_date.isoformat() if item.due_date else (item.due_date_text or "—")
            source = (
                format_timestamp(item.timestamp_seconds)
                if item.timestamp_seconds is not None
                else "—"
            )
            description = item.description.replace("|", "\\|")
            lines.append(f"| {owner} | {description} | {due} | {source} |")
        lines.append("")

    if analysis.risks:
        lines += ["## Risks", ""]
        for risk in analysis.risks:
            suffix = (
                f" _(source {format_timestamp(risk.timestamp_seconds)})_"
                if risk.timestamp_seconds is not None
                else ""
            )
            severity = f"**[{risk.severity}]** " if risk.severity else ""
            lines.append(f"- {severity}{risk.text}{suffix}")
        lines.append("")

    if analysis.open_questions:
        lines += ["## Open questions", ""]
        for question in analysis.open_questions:
            suffix = (
                f" _(source {format_timestamp(question.timestamp_seconds)})_"
                if question.timestamp_seconds is not None
                else ""
            )
            lines.append(f"- {question.text}{suffix}")
        lines.append("")

    if analysis.next_steps:
        lines += ["## Next steps", ""]
        lines += [f"- {step}" for step in analysis.next_steps]
        lines.append("")

    if analysis.template_fields:
        lines += ["## Template details", ""]
        for key, value in analysis.template_fields.items():
            lines.append(f"- **{key.replace('_', ' ').title()}:** {_render_value(value)}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _render_value(value: object) -> str:
    if isinstance(value, list):
        if not value:
            return "—"
        return "; ".join(_render_value(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{key}: {_render_value(val)}" for key, val in value.items() if val)
    return str(value)
