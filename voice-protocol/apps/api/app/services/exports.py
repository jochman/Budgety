"""Meeting exports: Markdown, JSON, DOCX and PDF."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.domain.timeline import format_duration, format_timestamp


@dataclass(slots=True)
class ExportOptions:
    include_transcript: bool = False
    include_timestamps: bool = True


@dataclass(slots=True)
class ExportSpeaker:
    name: str
    label: str
    speaking_seconds: float


@dataclass(slots=True)
class ExportItem:
    text: str
    timestamp_seconds: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ExportSegment:
    speaker: str
    start_seconds: float
    text: str


@dataclass(slots=True)
class MeetingExport:
    title: str
    created_at: datetime | None
    duration_seconds: float | None
    language: str | None
    status: str
    participants: list[ExportSpeaker] = field(default_factory=list)
    summary: str | None = None
    executive_summary: str | None = None
    protocol_markdown: str | None = None
    decisions: list[ExportItem] = field(default_factory=list)
    action_items: list[ExportItem] = field(default_factory=list)
    risks: list[ExportItem] = field(default_factory=list)
    open_questions: list[ExportItem] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    transcript: list[ExportSegment] = field(default_factory=list)
    generated_with: dict[str, Any] = field(default_factory=dict)


def to_markdown(data: MeetingExport, options: ExportOptions) -> str:
    lines: list[str] = [f"# {data.title}", ""]
    meta = []
    if data.created_at:
        meta.append(f"**Date:** {data.created_at.strftime('%Y-%m-%d %H:%M')}")
    if data.duration_seconds:
        meta.append(f"**Duration:** {format_duration(data.duration_seconds)}")
    if data.language:
        meta.append(f"**Language:** {data.language}")
    if meta:
        lines += ["  •  ".join(meta), ""]

    if data.participants:
        lines += ["## Participants", ""]
        lines += [
            f"- {speaker.name} ({format_duration(speaker.speaking_seconds)})"
            for speaker in data.participants
        ]
        lines.append("")

    if data.executive_summary:
        lines += ["## Executive summary", "", data.executive_summary, ""]
    if data.summary:
        lines += ["## Summary", "", data.summary, ""]

    lines += _markdown_section("Decisions", data.decisions, options)
    lines += _markdown_actions(data.action_items, options)
    lines += _markdown_section("Risks", data.risks, options)
    lines += _markdown_section("Open questions", data.open_questions, options)

    if data.next_steps:
        lines += ["## Next steps", ""]
        lines += [f"- {step}" for step in data.next_steps]
        lines.append("")

    if data.protocol_markdown:
        lines += ["## Protocol", "", data.protocol_markdown, ""]

    if options.include_transcript and data.transcript:
        lines += ["## Transcript", ""]
        for segment in data.transcript:
            stamp = (
                f"`{format_timestamp(segment.start_seconds)}` "
                if options.include_timestamps
                else ""
            )
            lines.append(f"**{segment.speaker}** {stamp}\n\n{segment.text}\n")

    return "\n".join(lines).strip() + "\n"


def _markdown_section(title: str, items: list[ExportItem], options: ExportOptions) -> list[str]:
    if not items:
        return []
    lines = [f"## {title}", ""]
    for item in items:
        suffix = (
            f" _(source {format_timestamp(item.timestamp_seconds)})_"
            if options.include_timestamps and item.timestamp_seconds is not None
            else ""
        )
        lines.append(f"- {item.text}{suffix}")
    lines.append("")
    return lines


def _markdown_actions(items: list[ExportItem], options: ExportOptions) -> list[str]:
    if not items:
        return []
    lines = [
        "## Action items",
        "",
        "| Owner | Action | Due | Status | Source |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in items:
        owner = item.extra.get("owner") or "—"
        due = item.extra.get("due") or "—"
        status = item.extra.get("status") or "open"
        source = (
            format_timestamp(item.timestamp_seconds)
            if options.include_timestamps and item.timestamp_seconds is not None
            else "—"
        )
        lines.append(f"| {owner} | {item.text} | {due} | {status} | {source} |")
    lines.append("")
    return lines


def to_json(data: MeetingExport, options: ExportOptions) -> str:
    payload: dict[str, Any] = {
        "meeting": {
            "title": data.title,
            "created_at": data.created_at.isoformat() if data.created_at else None,
            "duration_seconds": data.duration_seconds,
            "language": data.language,
            "status": data.status,
        },
        "participants": [
            {
                "name": speaker.name,
                "diarization_label": speaker.label,
                "speaking_seconds": speaker.speaking_seconds,
            }
            for speaker in data.participants
        ],
        "summary": data.summary,
        "executive_summary": data.executive_summary,
        "protocol_markdown": data.protocol_markdown,
        "decisions": [_item_json(item) for item in data.decisions],
        "action_items": [_item_json(item) for item in data.action_items],
        "risks": [_item_json(item) for item in data.risks],
        "open_questions": [_item_json(item) for item in data.open_questions],
        "next_steps": data.next_steps,
        "generated_with": data.generated_with,
    }
    if options.include_transcript:
        payload["transcript"] = [
            {
                "speaker": segment.speaker,
                "start_seconds": segment.start_seconds,
                "text": segment.text,
            }
            for segment in data.transcript
        ]
    return json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)


def _item_json(item: ExportItem) -> dict[str, Any]:
    payload = {"text": item.text, "timestamp_seconds": item.timestamp_seconds}
    payload.update(item.extra)
    return payload


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


def to_docx(data: MeetingExport, options: ExportOptions) -> bytes:
    from docx import Document
    from docx.shared import Pt

    document = Document()
    document.add_heading(data.title, level=0)

    meta_parts = []
    if data.created_at:
        meta_parts.append(data.created_at.strftime("%Y-%m-%d %H:%M"))
    if data.duration_seconds:
        meta_parts.append(format_duration(data.duration_seconds))
    if data.language:
        meta_parts.append(data.language)
    if meta_parts:
        paragraph = document.add_paragraph(" • ".join(meta_parts))
        paragraph.runs[0].font.size = Pt(9)

    if data.participants:
        document.add_heading("Participants", level=1)
        for speaker in data.participants:
            document.add_paragraph(
                f"{speaker.name} — {format_duration(speaker.speaking_seconds)}", style="List Bullet"
            )

    if data.executive_summary:
        document.add_heading("Executive summary", level=1)
        document.add_paragraph(data.executive_summary)
    if data.summary:
        document.add_heading("Summary", level=1)
        document.add_paragraph(data.summary)

    for title, items in (
        ("Decisions", data.decisions),
        ("Risks", data.risks),
        ("Open questions", data.open_questions),
    ):
        if not items:
            continue
        document.add_heading(title, level=1)
        for item in items:
            suffix = (
                f"  [{format_timestamp(item.timestamp_seconds)}]"
                if options.include_timestamps and item.timestamp_seconds is not None
                else ""
            )
            document.add_paragraph(f"{item.text}{suffix}", style="List Bullet")

    if data.action_items:
        document.add_heading("Action items", level=1)
        table = document.add_table(rows=1, cols=5)
        table.style = "Light Grid Accent 1"
        headers = ("Owner", "Action", "Due", "Status", "Source")
        for index, header in enumerate(headers):
            table.rows[0].cells[index].text = header
        for item in data.action_items:
            row = table.add_row().cells
            row[0].text = str(item.extra.get("owner") or "—")
            row[1].text = item.text
            row[2].text = str(item.extra.get("due") or "—")
            row[3].text = str(item.extra.get("status") or "open")
            row[4].text = (
                format_timestamp(item.timestamp_seconds)
                if item.timestamp_seconds is not None
                else "—"
            )

    if data.next_steps:
        document.add_heading("Next steps", level=1)
        for step in data.next_steps:
            document.add_paragraph(step, style="List Bullet")

    if options.include_transcript and data.transcript:
        document.add_heading("Transcript", level=1)
        for segment in data.transcript:
            stamp = (
                f" [{format_timestamp(segment.start_seconds)}]"
                if options.include_timestamps
                else ""
            )
            paragraph = document.add_paragraph()
            paragraph.add_run(f"{segment.speaker}{stamp}: ").bold = True
            paragraph.add_run(segment.text)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def to_pdf(data: MeetingExport, options: ExportOptions) -> bytes:
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=data.title,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body", parent=styles["BodyText"], alignment=TA_LEFT, spaceAfter=6, leading=14
    )
    story: list[Any] = [Paragraph(_escape(data.title), styles["Title"])]

    meta = []
    if data.created_at:
        meta.append(data.created_at.strftime("%Y-%m-%d %H:%M"))
    if data.duration_seconds:
        meta.append(format_duration(data.duration_seconds))
    if data.language:
        meta.append(data.language)
    if meta:
        story.append(Paragraph(_escape(" • ".join(meta)), styles["Italic"]))
    story.append(Spacer(1, 8))

    if data.participants:
        story.append(Paragraph("Participants", styles["Heading2"]))
        story.append(
            ListFlowable(
                [
                    ListItem(
                        Paragraph(
                            _escape(
                                f"{speaker.name} — {format_duration(speaker.speaking_seconds)}"
                            ),
                            body,
                        )
                    )
                    for speaker in data.participants
                ],
                bulletType="bullet",
            )
        )

    for title, text in (
        ("Executive summary", data.executive_summary),
        ("Summary", data.summary),
    ):
        if text:
            story.append(Paragraph(title, styles["Heading2"]))
            for paragraph in text.split("\n\n"):
                story.append(Paragraph(_escape(paragraph), body))

    for title, items in (
        ("Decisions", data.decisions),
        ("Action items", data.action_items),
        ("Risks", data.risks),
        ("Open questions", data.open_questions),
    ):
        if not items:
            continue
        story.append(Paragraph(title, styles["Heading2"]))
        entries = []
        for item in items:
            prefix = f"{item.extra.get('owner')}: " if item.extra.get("owner") else ""
            suffix = (
                f" [{format_timestamp(item.timestamp_seconds)}]"
                if options.include_timestamps and item.timestamp_seconds is not None
                else ""
            )
            due = f" (due {item.extra['due']})" if item.extra.get("due") else ""
            entries.append(ListItem(Paragraph(_escape(f"{prefix}{item.text}{due}{suffix}"), body)))
        story.append(ListFlowable(entries, bulletType="bullet"))

    if data.next_steps:
        story.append(Paragraph("Next steps", styles["Heading2"]))
        story.append(
            ListFlowable(
                [ListItem(Paragraph(_escape(step), body)) for step in data.next_steps],
                bulletType="bullet",
            )
        )

    if options.include_transcript and data.transcript:
        story.append(Paragraph("Transcript", styles["Heading2"]))
        for segment in data.transcript:
            stamp = (
                f" [{format_timestamp(segment.start_seconds)}]"
                if options.include_timestamps
                else ""
            )
            story.append(
                Paragraph(
                    f"<b>{_escape(segment.speaker + stamp)}</b>: {_escape(segment.text)}", body
                )
            )

    document.build(story)
    return buffer.getvalue()


def _escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
