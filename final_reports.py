from io import BytesIO
from xml.sax.saxutils import escape
import zipfile
import pandas as pd
import streamlit as st

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer,
    LongTable, TableStyle, PageBreak
)

from solver.app.pdfs import seating_pdf
from schedule_refs import reference_map
from visual_reports import render_visual_report

MODULES = {
    "calendar": ("01_Academic_Calendar", "Academic Calendar"),
    "timetable": ("02_Class_Timetable", "Class Timetable"),
    "seating": ("03_Examination_Seating", "Examination Seating"),
    "roster": ("04_Invigilation_Roster", "Invigilation Roster"),
    "workload": ("05_Faculty_Workload", "Faculty Workload")
}

TABLES = {
    "calendar": {"Calendar": "calendar_rows"},
    "timetable": {
        "Weekly Timetable": "timetable_grid",
        "Class Details": "timetable_long"
    },
    "seating": {
        "Room Summary": "summary_rows",
        "Student Seating": "seat_rows"
    },
    "roster": {"Faculty Duties": "roster_rows"},
    "workload": {"Faculty Workload": "workload_rows"}
}


def report_tables(module, draft, history, reference):
    payload = draft["payload"]

    tables = {
        "Report Information": [
            {"Field": "Schedule Reference", "Value": reference},
            {"Field": "Module", "Value": MODULES[module][1]},
            {"Field": "Status", "Value": draft["status"]},
            {"Field": "Created UTC", "Value": draft["created"]}
        ]
    }

    for name, key in TABLES[module].items():
        tables[name] = payload.get(key, [])

    tables["Validation Issues"] = payload.get("issues", [])

    tables["Approval History"] = [
        {
            "Action": h["action"],
            "Performed By": h["performed_by"],
            "Role": h["role"],
            "Comments": h["comments"],
            "Date UTC": h["created_at"]
        }
        for h in history
        if h["draft_id"] == draft["id"]
    ]

    return tables


def excel_report(tables):
    buffer = BytesIO()

    with pd.ExcelWriter(
        buffer, engine="openpyxl"
    ) as writer:

        for name, records in tables.items():
            df = pd.DataFrame(records)

            df.columns = [
                str(c).replace("_", " ").title()
                for c in df.columns
            ]

            for column in df.columns:
                df[column] = df[column].map(
                    lambda v: "'" + v
                    if isinstance(v, str)
                    and v.startswith(("=", "+", "-", "@"))
                    else v
                )

            df.to_excel(
                writer,
                sheet_name=name[:31],
                index=False
            )

            sheet = writer.sheets[name[:31]]
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions

            for column in sheet.columns:
                width = max(
                    len(str(c.value or ""))
                    for c in column
                )
                sheet.column_dimensions[
                    column[0].column_letter
                ].width = min(width + 3, 55)

    return buffer.getvalue()


def pdf_report(module, draft, tables):
    buffer = BytesIO()
    styles = getSampleStyleSheet()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=30,
        bottomMargin=30
    )

    story = [
        Paragraph(
            "VIIT - Final Academic Report",
            styles["Title"]
        ),
        Paragraph(
            MODULES[module][1],
            styles["Heading1"]
        ),
        Paragraph(
            "Published Schedule",
            styles["Normal"]
        ),
        Spacer(1, 12)
    ]

    for name, records in tables.items():

        story.append(
            Paragraph(escape(name), styles["Heading2"])
        )

        if not records:
            story.append(
                Paragraph("No records available.", styles["Normal"])
            )
            continue

        df = pd.DataFrame(records).fillna("")

        headers = [
            str(c).replace("_", " ").title()
            for c in df.columns
        ]

        cell_style = styles["Normal"].clone("TableCell")
        cell_style.fontSize = 7
        cell_style.leading = 9

        def cell(value):
            return Paragraph(
                escape(str(value)),
                cell_style
            )

        data = [[cell(c) for c in headers]]

        data.extend([
            [cell(v) for v in row]
            for row in df.itertuples(index=False, name=None)
        ])

        table = LongTable(
            data,
            repeatRows=1,
            colWidths=[doc.width / len(headers)] * len(headers)
        )

        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0),
             colors.HexColor("#DCE6F5")),
            ("GRID", (0, 0), (-1, -1),
             0.35, colors.lightgrey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F1F5F9")])
        ]))

        story.extend([table, Spacer(1, 15)])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(24, 15, "VIIT Academic Administration")
        canvas.drawRightString(
            landscape(A4)[0] - 24,
            15,
            f"Page {doc.page}"
        )

    doc.build(
        story,
        onFirstPage=footer,
        onLaterPages=footer
    )

    return buffer.getvalue()


def render_final_reports(store, user, history):

    if user["role"] not in ("admin", "hod"):
        st.error("Access denied.")
        return

    st.title("Final Academic Reports")
    st.caption(
        "Published schedules only. "
        "Official review and export center."
    )

    refs = reference_map(store)

    with store.connect() as conn:
        conn.execute("BEGIN")
        records = conn.execute("""
            SELECT d.*
            FROM finals f
            JOIN drafts d ON d.id = f.draft_id
            WHERE d.status = 'Published'
        """).fetchall()

    import json

    published = {}

    for row in records:
        draft = dict(row)
        draft["payload"] = json.loads(draft["payload"])

        if draft["module"] in MODULES:
            published[draft["module"]] = draft

    st.metric(
        "Published Modules",
        f"{len(published)} / 5"
    )

    if not published:
        st.info("No published schedules available.")
        return

    for module, (_, title) in MODULES.items():
        if module in published:
            draft = published[module]
            st.success(
                f"{title} | "
                f"{refs.get(draft['id'], 'Unknown')} | Published"
            )
        else:
            st.warning(f"{title} | Not published")

    st.divider()

    module = st.selectbox(
        "Choose Final Report",
        [m for m in MODULES if m in published],
        format_func=lambda m: MODULES[m][1],
        key="final_report_module"
    )

    draft = published[module]
    filename, title = MODULES[module]
    reference = refs.get(draft["id"], "Unknown")

    tables = report_tables(
        module, draft, history, reference
    )

    st.subheader(title)
    st.caption(f"Active published version: {reference}")

    a, b = st.columns(2)

    a.download_button(
        "Download Complete PDF",
        pdf_report(module, draft, tables),
        file_name=f"{filename}_{reference}.pdf",
        mime="application/pdf"
    )

    b.download_button(
        "Download Complete Excel",
        excel_report(tables),
        file_name=f"{filename}_{reference}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    if module == "seating":
        st.download_button(
            "Download Printable Room Seating Layout",
            seating_pdf(draft["payload"]),
            file_name=f"Seating_Layouts_{reference}.pdf",
            mime="application/pdf"
        )

    st.divider()

    render_visual_report(draft["payload"], module)

    if module == "seating":
        st.subheader("Room-wise Seat Layout")

        rows = pd.DataFrame(
            draft["payload"].get("seat_rows", [])
        )

        if not rows.empty:
            session = st.selectbox(
                "Layout Session",
                sorted(rows["session_id"].unique()),
                key="layout_session"
            )

            selected = rows[rows["session_id"] == session]

            room = st.selectbox(
                "Layout Room",
                sorted(selected["room_id"].unique()),
                key="layout_room"
            )

            selected = selected[selected["room_id"] == room].copy()

            selected["Student"] = (
                selected["roll_no"].astype(str)
                + " | "
                + selected["subject_code"].astype(str)
            )

            grid = selected.pivot(
                index="row",
                columns="column",
                values="Student"
            ).fillna("Empty")

            st.caption("Front of examination room")
            st.dataframe(grid, width="stretch")

    st.divider()
    st.subheader("Complete Academic Report Package")

    if st.button("Prepare All Final Reports"):

        with st.spinner("Preparing report package..."):
            buffer = BytesIO()

            with zipfile.ZipFile(
                buffer, "w", zipfile.ZIP_DEFLATED
            ) as archive:

                for m, item in published.items():
                    name = MODULES[m][0]
                    ref = refs.get(item["id"], "Unknown")

                    data = report_tables(
                        m, item, history, ref
                    )

                    archive.writestr(
                        f"{name}_{ref}.pdf",
                        pdf_report(m, item, data)
                    )

                    archive.writestr(
                        f"{name}_{ref}.xlsx",
                        excel_report(data)
                    )

                    if m == "seating":
                        archive.writestr(
                            "Seating_Room_Layouts.pdf",
                            seating_pdf(item["payload"])
                        )

                archive.writestr(
                    "06_Approval_History.xlsx",
                    excel_report({"Approval History": history})
                )

            st.download_button(
                "Download All Final Reports ZIP",
                buffer.getvalue(),
                file_name="VIIT_Final_Reports.zip",
                mime="application/zip"
            )
