"""Printable seating PDF: one door notice + one seat grid per room per session."""
from __future__ import annotations

import io
from collections import defaultdict

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .common import clean_rows, s, slot_rank, to_int


def seating_pdf(payload: dict) -> bytes:
    seats = clean_rows(payload.get("seat_rows"))
    summary = clean_rows(payload.get("summary_rows"))
    college = s(payload.get("college_name")) or "Vignan's Institute of Information Technology"
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title="Exam Seating Plan")
    story = []

    by_room = defaultdict(list)
    for r in seats:
        by_room[(s(r.get("session_id")), s(r.get("date")), s(r.get("slot")), s(r.get("room_id")))].append(r)
    sum_by_room = defaultdict(list)
    for r in summary:
        sum_by_room[(s(r.get("session_id")), s(r.get("room_id")))].append(r)

    if not by_room:
        story.append(Paragraph("No seating rows were supplied.", styles["Title"]))

    first = True
    for (sid, dte, slot, room), rows in sorted(by_room.items(), key=lambda kv: (kv[0][1], slot_rank(kv[0][2]), kv[0][0], kv[0][3])):
        if not first:
            story.append(PageBreak())
        first = False
        story.append(Paragraph(college, styles["Title"]))
        story.append(Paragraph(f"Examination Seating &mdash; Session {sid} &middot; {dte} {slot} &middot; "
                               f"<b>Room {room}</b>", styles["Heading2"]))
        # door notice
        notice = [["Group", "From roll", "To roll", "Count"]]
        for r in sum_by_room.get((sid, room), []):
            notice.append([s(r.get("group")), s(r.get("from_roll")), s(r.get("to_roll")), s(r.get("count"))])
        notice.append(["Total", "", "", str(len(rows))])
        t = Table(notice, hAlign="LEFT", colWidths=[60 * mm, 50 * mm, 50 * mm, 25 * mm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3b6f")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
        ]))
        story += [t, Spacer(1, 6 * mm)]

        # seat grid
        max_r = max(to_int(r.get("row"), 1) for r in rows)
        max_c = max(to_int(r.get("column"), 1) for r in rows)
        grid = [[""] + [f"C{c}" for c in range(1, max_c + 1)]]
        cell = {(to_int(r.get("row")), to_int(r.get("column"))): r for r in rows}
        for rr in range(1, max_r + 1):
            line = [f"R{rr}"]
            for c in range(1, max_c + 1):
                x = cell.get((rr, c))
                line.append(f"{s(x.get('roll_no'))}\n{s(x.get('subject_code'))}" if x else "")
            grid.append(line)
        avail_w = landscape(A4)[0] - 24 * mm - 12 * mm
        cw = min(32 * mm, avail_w / max(1, max_c))
        g = Table(grid, colWidths=[12 * mm] + [cw] * max_c, hAlign="LEFT")
        g.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef9")),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#e8eef9")),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story += [Paragraph("Seat layout (front of room at top)", styles["Heading4"]), g, Spacer(1, 8 * mm),
                  Paragraph("Invigilator signature: ______________________ &nbsp;&nbsp;&nbsp; "
                            "Absentees: ______________________", styles["Normal"])]

    doc.build(story)
    return buf.getvalue()
