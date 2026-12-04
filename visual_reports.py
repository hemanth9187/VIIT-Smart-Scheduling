# PROFESSIONAL REPORT UPGRADE
from io import BytesIO
import calendar
import pandas as pd
import streamlit as st



def excel_bytes(df):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Report")
        sheet = writer.sheets["Report"]
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            width = max(len(str(c.value or "")) for c in column)
            sheet.column_dimensions[column[0].column_letter].width = min(width + 3, 50)
    return buffer.getvalue()


def show_table(rows, name):
    if not rows:
        st.info("No records available.")
        return

    df = pd.DataFrame(rows)
    df.columns = [
        c.replace("_", " ").title()
        for c in df.columns
    ]

    st.caption(f"{len(df):,} records")
    st.dataframe(df, hide_index=True, width="stretch")

    a, b = st.columns(2)

    a.download_button(
        "Download Excel",
        excel_bytes(df),
        file_name=name + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="excel_" + name
    )

    b.download_button(
        "Download CSV",
        df.to_csv(index=False),
        file_name=name + ".csv",
        mime="text/csv",
        key="csv_" + name
    )


def render_visual_report(payload, module):
    stats = payload.get("stats", {})

    if module == "calendar":
        cols = [*st.columns(2), *st.columns(2)]

        cols[0].metric(
            "Working Days",
            stats.get("instruction_days", 0)
        )
        cols[1].metric(
            "Exam Days",
            stats.get("exam_days", 0)
        )
        cols[2].metric(
            "Holidays",
            stats.get("holidays", 0)
        )
        cols[3].metric(
            "Required Days",
            stats.get("min_instruction_days", 90)
        )

        st.caption(
            f"Semester: {stats.get('semester_start', '')}"
            f" to {stats.get('semester_end', '')}"
        )

        df = pd.DataFrame(
            payload.get("calendar_rows", [])
        )

        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
            df["month"] = df["date"].dt.strftime("%B %Y")

            month = st.selectbox(
                "Select Month",
                df["month"].unique()
            )

            selected = df[df["month"] == month]
            first = selected.iloc[0]["date"]

            lookup = {
                r["date"].day: r
                for _, r in selected.iterrows()
            }

            st.subheader(month)
            st.caption(
                "🟢 Classes | 🔴 Holiday | "
                "🟠 Exam | 🔵 Break"
            )

            for col, day in zip(
                st.columns(7),
                ["Mon", "Tue", "Wed", "Thu",
                 "Fri", "Sat", "Sun"]
            ):
                col.markdown(f"**{day}**")

            icons = {
                "Instruction": "🟢",
                "Holiday": "🔴",
                "Exam": "🟠",
                "Break": "🔵",
                "Gap": "⚪"
            }

            for week in calendar.Calendar(
                firstweekday=0
            ).monthdayscalendar(first.year, first.month):

                for col, day in zip(
                    st.columns(7), week
                ):
                    if not day:
                        continue

                    with col:
                        with st.container(border=True):
                            st.markdown(f"**{day}**")
                            row = lookup.get(day)

                            if row is not None:
                                kind = row["day_type"]
                                st.caption(
                                    icons.get(kind, "") +
                                    " " + kind
                                )

            st.subheader("Monthly Schedule")

            selected = selected.copy()
            selected["date"] = (
                selected["date"]
                .dt.strftime("%d %b %Y")
            )

            show_table(
                selected.drop(columns=["month"])
                .to_dict("records"),
                "Academic Calendar"
            )

    elif module == "timetable":
        df = pd.DataFrame(
            payload.get("timetable_long", [])
        )

        if not df.empty:
            a, b, c = st.columns(3)
            a.metric("Sections", df["section_id"].nunique())
            b.metric("Class Periods", len(df))
            c.metric(
                "Schedule Result",
                payload.get("solver_status", "")
            )

            section = st.selectbox(
                "Select Class",
                sorted(df["section_id"].unique())
            )

            selected = df[df["section_id"] == section].copy()

            days = stats.get(
                "days",
                ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            )

            periods = int(
                stats.get("periods_per_day", 7)
            )

            selected["Class"] = (
                selected["subject_name"].astype(str)
                + " | "
                + selected["faculty_names"].astype(str)
            )

            grid = selected.pivot_table(
                index="period",
                columns="day",
                values="Class",
                aggfunc="first"
            ).reindex(
                index=range(1, periods + 1),
                columns=days
            ).fillna("Free")

            grid.index = [
                f"Period {p}" for p in grid.index
            ]

            st.subheader("Weekly Class Timetable")

            st.dataframe(
                grid,
                width="stretch",
                height=400
            )

            st.download_button(
                "Download Timetable",
                grid.to_csv(),
                file_name=f"Timetable_{section}.csv"
            )

            with st.expander("Faculty and Classroom Details"):
                show_table(
                    selected.drop(columns=["Class"])
                    .to_dict("records"),
                    "Class Details"
                )


    elif module == "seating":

        records = payload.get("seat_rows", [])
        summary = payload.get("summary_rows", [])

        sessions = sorted({
            r["session_id"] for r in records
        })

        a, b = st.columns(2)
        a.metric("Unique Students", len({
            r["roll_no"] for r in records
        }))
        b.metric("Seat Allocations", len(records))

        c, d = st.columns(2)
        c.metric("Exam Sessions", len(sessions))
        d.metric("Room Sessions", len({
            (r["session_id"], r["room_id"])
            for r in records
        }))

        st.caption("Statistics above cover the complete schedule.")

        session = st.selectbox(
            "Choose Exam Session",
            ["All Sessions"] + sessions
        )

        if session != "All Sessions":
            records = [
                r for r in records
                if r["session_id"] == session
            ]
            summary = [
                r for r in summary
                if r["session_id"] == session
            ]

        room = st.selectbox(
            "Choose Examination Room",
            ["All Rooms"] + sorted({
                r["room_id"] for r in records
            })
        )

        if room != "All Rooms":
            records = [
                r for r in records
                if r["room_id"] == room
            ]
            summary = [
                r for r in summary
                if r["room_id"] == room
            ]

        st.subheader("Room Summary")
        show_table(summary, "Room Summary")

        st.subheader("Student Seating Plan")
        show_table(records, "Student Seating")

    elif module == "roster":

        records = payload.get("roster_rows", [])

        a, b = st.columns(2)
        a.metric("Total Duties", len(records))
        b.metric("Assigned Faculty", len({
            r["faculty_id"] for r in records
        }))

        sessions = sorted({
            r["session_id"] for r in records
        })

        session = st.selectbox(
            "Choose Exam Session",
            ["All Sessions"] + sessions
        )

        if session != "All Sessions":
            records = [
                r for r in records
                if r["session_id"] == session
            ]

        st.subheader("Faculty Examination Duties")
        show_table(records, "Invigilation Report")

    elif module == "workload":
        df = pd.DataFrame(
            payload.get("workload_rows", [])
        )

        if not df.empty:
            a, b, c, d = [*st.columns(2), *st.columns(2)]

            a.metric("Total Faculty", len(df))
            b.metric("Overloaded", stats.get("overloaded", 0))
            c.metric("Underloaded", stats.get("underloaded", 0))
            d.metric(
                "Not in Timetable",
                int(df["status"].str.startswith(
                    "Not in timetable"
                ).sum())
            )

            st.subheader("Department Workload")

            st.bar_chart(
                df.groupby("department")["teaching_periods"]
                .sum()
            )

            st.subheader("Faculty Workload Status")

            st.bar_chart(
                df["status"].value_counts()
            )

            department = st.selectbox(
                "Select Department",
                ["All"] + sorted(df["department"].unique())
            )

            if department != "All":
                df = df[df["department"] == department]

            st.subheader("Faculty Workload Report")

            show_table(
                df.to_dict("records"),
                "Faculty Workload"
            )

            st.caption(
                "Review suggested changes against faculty "
                "expertise and availability before applying."
            )

    if payload.get("issues"):
        st.subheader("Warnings and Recommendations")

        for item in payload["issues"]:
            msg = item.get("message", str(item))
            severity = item.get("severity", "info")

            if severity == "error":
                st.error(msg)
            elif severity == "warning":
                st.warning(msg)
            else:
                st.info(msg)

    with st.expander("Advanced Technical Details"):
        st.json(payload)

