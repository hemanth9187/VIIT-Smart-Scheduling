# CONSOLIDATED WORKFLOW UPGRADE
import os
import hashlib
import hmac
import json
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from storage import Store
from modules import run, pdf_for

st.set_page_config(
    page_title="VIIT Smart Scheduling",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

# AUTHENTICATED PORTAL
from login_ui import require_login
from approval_service import perform_action, get_history

# Initialize database before authentication
store = Store()

from auth import initialize, setup_cloud_accounts, demo_mode, setup_demo_accounts
initialize()
if demo_mode():
    setup_demo_accounts()
    from demo_seed import seed_demo
    with st.spinner("Preparing demo schedules (first start only)…"):
        seed_demo(store)
else:
    setup_cloud_accounts()

user = require_login()
role = user["role"]

if role not in ("admin", "hod"):
    st.error("Access denied.")
    st.stop()

MODULES = {
    "Academic Calendar": ("calendar", "calendar_rows"),
    "Timetable Generator": ("timetable", "timetable_long"),
    "Examination Seating": ("seating", "seat_rows"),
    "Invigilation Roster": ("roster", "roster_rows"),
    "Faculty Workload": ("workload", "workload_rows"),
}

st.markdown("""
<style>
.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
}
[data-testid="stMetric"] {
    background: #1E293B;
    border: 1px solid #334155;
    padding: 18px;
    border-radius: 12px;
}
[data-testid="stSidebar"] {
    background: #111827;
}
.stButton > button {
    border-radius: 8px;
}
</style>
""", unsafe_allow_html=True)

# FINAL UI UPGRADE
rows = store.status()

with store.connect() as conn:
    active = {
        r["module"]: r["draft_id"]
        for r in conn.execute(
            "SELECT module, draft_id FROM finals"
        )
    }

def navigate(destination):
    st.session_state["navigation"] = destination

def open_notification(draft_id, notification_id):
    mark_read(user["id"], notification_id)
    st.session_state["review_target"] = draft_id
    navigate("Approval & Publishing")



# SIMPLE UI REFERENCES

PREFIXES = {
    "calendar": "CAL",
    "timetable": "TT",
    "seating": "SEAT",
    "roster": "INV",
    "workload": "WL"
}

from schedule_refs import reference_map

def schedule_ref(ident):
    return reference_map().get(ident, "Unknown")

def is_previous(record):
    current = active.get(record["module"])

    if not current or current == record["id"]:
        return False

    with store.connect() as conn:
        result = conn.execute(
            """
            SELECT 1
            FROM drafts a, drafts b
            WHERE a.id = ? AND b.id = ?
            AND (
                a.created > b.created
                OR (
                    a.created = b.created
                    AND a.rowid > b.rowid
                )
            )
            """,
            (current, record["id"])
        ).fetchone()

    return result is not None

def friendly_status(record):
    if active.get(record["module"]) == record["id"]:
        return "Active Schedule"

    if is_previous(record) or record["status"] == "Published":
        return "Previous Version"

    if record["status"] == "Pending":
        return (
            "Approval Requested"
            if record["id"] in requested_ids()
            else "Draft — Not Submitted"
        )

    return {
        "Pending": "Awaiting HoD Review",
        "Approved": "Approved by HoD",
        "Returned": "Needs Correction"
    }.get(record["status"], record["status"])

def draft_label(ident):
    draft = store.get(ident)
    return (
        f"{schedule_ref(ident)} | "
        f"{draft['module'].title()} | "
        f"{friendly_status(draft)}"
    )

def schedule_select(title, option_ids, key, default_index=0):
    """Schedule dropdown whose labels (which include the status) stay current.

    Streamlit keeps showing a selected option's old text when only its label
    changes, e.g. "Not Submitted" after approval was requested. The widget key
    therefore follows the labels, and the chosen schedule is remembered
    separately so the selection survives the key change."""
    labels = {ident: draft_label(ident) for ident in option_ids}
    signature = hashlib.sha1(
        "|".join(labels[i] for i in option_ids).encode("utf-8")
    ).hexdigest()[:10]
    remembered = st.session_state.get("chosen_" + key)
    selected = st.selectbox(
        title,
        option_ids,
        format_func=labels.get,
        index=option_ids.index(remembered) if remembered in option_ids else default_index,
        key=f"{key}_{signature}"
    )
    st.session_state["chosen_" + key] = selected
    return selected


def friendly_text(content):
    if isinstance(content, str):
        for ident, ref in reference_map().items():
            content = content.replace(ident, ref)
    return content


# NOTIFICATION CENTER
from notification_service import (
    initialize as initialize_notifications,
    request_approval,
    requested_ids,
    get_notifications,
    mark_read
)

initialize_notifications()

submitted_ids = requested_ids()
notifications = get_notifications(user["id"])
unread = sum(not n["is_read"] for n in notifications)

with st.sidebar:
    st.title("VIIT Smart Scheduling")

    @st.fragment(run_every="10s")
    def notification_badge():
        current = get_notifications(user["id"])
        count = sum(not n["is_read"] for n in current)

        if st.button(
            f"🔔 Notifications ({count})",
            width="stretch",
            key="notification_badge"
        ):
            st.session_state["navigation"] = "Notifications"
            st.rerun(scope="app")

    notification_badge()


    if role == "admin":
        st.caption("Administrator Portal")
        allowed_pages = [
            "Overview",
            *MODULES.keys(),
            "Approval & Publishing",
            "Approval History",
            "AI Assistant",
            "Data Management"
        ]
    else:
        st.caption("Head of Department Portal")
        allowed_pages = [
            "Approval & Publishing",
            "Approval History",
            "Published Reports"
        ]

    if "Published Reports" in allowed_pages:
        allowed_pages.remove("Published Reports")

    allowed_pages.append("Final Reports Center")
    allowed_pages.append("Notifications")

    if st.session_state.get("navigation") not in allowed_pages:
        st.session_state["navigation"] = allowed_pages[0]

    page = st.radio(
        "Navigation",
        allowed_pages,
        key="navigation"
    )

    st.divider()
    from storage import persistent_storage_configured
    if not persistent_storage_configured() and (os.getenv("VIIT_ADMIN_PASSWORD") or demo_mode()):
        st.caption(
            "⚠️ Demo storage: data resets when the app restarts. "
            "Admins can back up and restore it under Data Management."
        )
    st.caption("VIIT Academic Administration")


def show_payload(payload, module):
    from visual_reports import render_visual_report
    render_visual_report(payload, module)


def render_module(title, module):
    st.title(title)

    if module == "roster":
        st.caption(
            "Requires a published examination seating plan."
        )

    if module == "workload":
        st.caption(
            "Uses the published timetable and available roster."
        )

    from input_workspace import render_inputs
    ready, input_data = render_inputs(module, store, user)

    if not ready:
        st.caption("Review and confirm inputs to enable generation.")

    if st.button(
        "Validate & Generate Schedule",
        disabled=not ready,
        type="primary",
        key=f"generate_{module}"
    ):
        try:
            with st.spinner("Preparing your schedule..."):
                result = run(module, store, data=input_data)

            if result.get("error"):
                st.error(result["error"])
            elif result.get("draft_id"):
                st.success("Schedule created. Request HoD approval when ready.")
                st.session_state[f"chosen_select_{module}"] = result["draft_id"]
            else:
                st.warning("Result is not eligible for approval.")

            if result.get("summary_text"):
                st.info(result["summary_text"])
            with st.expander("Technical Details"):
                st.json(result)

        except Exception as e:
            st.error(str(e))

    st.divider()

    st.subheader("Step 3 - Schedule Output")

    module_rows = [
        r for r in store.status()
        if r["module"] == module
    ]

    published = store.final(module)

    if not published:
        st.info("No published version available.")

    if not module_rows:
        st.info("Generate your first draft.")
        return


    show_history = st.checkbox(
        "Show Previous Versions",
        key=f"history_{module}"
    )

    if not show_history:
        module_rows = [
            r for r in module_rows
            if not is_previous(r)
            and (
                r["status"] in ("Pending", "Approved")
                or active.get(module) == r["id"]
            )
        ]

    if not module_rows:
        st.info("No current schedules. Enable previous versions to view history.")
        return

    option_ids = [r["id"] for r in module_rows]
    selected = schedule_select(
        "Choose Schedule",
        option_ids,
        f"select_{module}",
        default_index=next(
            (i for i, ident in enumerate(option_ids) if ident == active.get(module)), 0
        )
    )

    draft = store.get(selected)

    if role == "admin" and draft["status"] == "Pending":
        if selected in submitted_ids:
            st.info("Approval requested. Awaiting HoD review.")
        else:
            st.caption(
                "Submit this schedule to the HoD for review."
            )

            request_comments = st.text_area(
                "Approval request notes (optional)",
                key="request_notes_" + selected
            )

            if st.button(
                "Request HoD Approval",
                type="primary",
                key="request_" + selected
            ):
                try:
                    request_approval(
                        user["id"], selected, request_comments
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))


    if active.get(module) == selected:
        st.success("Viewing active published version")
    else:
        st.info("Viewing " + friendly_status(draft))

    with st.expander("Version Details"):
        st.write("Schedule Reference:", schedule_ref(selected))
        st.write("Created:", draft["created"])

    show_payload(draft["payload"], module)

    st.download_button(
        "Download Technical Data",
        json.dumps(draft["payload"], indent=2),
        file_name=f"{schedule_ref(selected)}.json",
        mime="application/json"
    )

    if module == "seating":
        st.download_button(
            "Download Seating PDF",
            pdf_for(selected, store),
            file_name=f"{schedule_ref(selected)}.pdf",
            mime="application/pdf"
        )


if page == "Overview":
    st.title("VIIT Smart Scheduling")
    st.caption(
        "Central AI-powered academic administration"
    )

    calendar = store.final("calendar")
    timetable = store.final("timetable")
    seating = store.final("seating")
    roster = store.final("roster")
    workload = store.final("workload")

    c1, c2 = st.columns(2)
    c1.metric(
        "Published Instruction Days",
        calendar.get("stats", {}).get(
            "instruction_days", "Not published"
        )
    )
    c2.metric(
        "Scheduled Class Periods",
        len(timetable.get("timetable_long", []))
    )

    c3, c4 = st.columns(2)
    c3.metric(
        "Student Seat Allocations",
        len(seating.get("seat_rows", []))
    )
    c4.metric(
        "Faculty Examination Duties",
        len(roster.get("roster_rows", []))
    )

    st.divider()
    st.subheader("System Health")

    a, b, c = st.columns(3)
    a.metric("Active Modules", f"{len(active)}/5")
    b.metric(
        "Pending Reviews",
        sum(r["status"] == "Pending" and r["id"] in submitted_ids and not is_previous(r) for r in rows)
    )
    c.metric(
        "Faculty Overloaded",
        workload.get("stats", {}).get(
            "overloaded", 0
        ) if workload else "Not published"
    )

    if not calendar:
        st.warning(
            "Academic calendar has not been published."
        )

    seating_sessions = {
        r.get("session_id")
        for r in seating.get("seat_rows", [])
        if r.get("session_id")
    }

    roster_sessions = {
        r.get("session_id")
        for r in roster.get("roster_rows", [])
        if r.get("session_id")
    }

    missing = sorted(
        roster_sessions - seating_sessions
    )

    if missing:
        st.warning(
            "Published seating is unavailable for "
            + ", ".join(missing)
            + ". Review provisional room assignments."
        )

    st.divider()
    st.subheader("Scheduling Workspace")

    descriptions = {
        "Academic Calendar":
            "Plan instruction days, holidays and exams.",
        "Timetable Generator":
            "Create weekly class and faculty schedules.",
        "Examination Seating":
            "Allocate students to examination rooms.",
        "Invigilation Roster":
            "Assign examination duties to faculty.",
        "Faculty Workload":
            "Review teaching hours and workload limits.",
        "Approval & Publishing":
            "Review, approve and publish exact drafts."
    }

    pages = [
        *MODULES.keys(),
        "Approval & Publishing"
    ]

    for i in range(0, len(pages), 2):
        cols = st.columns(2)

        for col, title in zip(cols, pages[i:i+2]):
            with col:
                with st.container(border=True):
                    st.markdown("### " + title)
                    st.caption(descriptions[title])

                    if title in MODULES:
                        module = MODULES[title][0]
                        if module in active:
                            st.success("Published version available")
                        else:
                            st.warning("Awaiting publication")
                    else:
                        st.info("Human-controlled approval")

                    st.button(
                        "Open Module",
                        key="open_" + title,
                        on_click=navigate,
                        args=(title,),
                        width="stretch"
                    )

    st.divider()

    with st.container(border=True):
        st.subheader("Central AI Assistant")
        st.write(
            "Generate schedules, inspect drafts and "
            "review scheduling warnings using one AI agent."
        )
        st.button(
            "Open AI Assistant",
            type="primary",
            on_click=navigate,
            args=("AI Assistant",),
            width="stretch"
        )

    with st.expander("Recent Activity and Draft History"):
        if rows:
            st.dataframe(
                rows,
                hide_index=True,
                width="stretch"
            )
            st.bar_chart(
                pd.DataFrame(rows)["status"].value_counts()
            )
        else:
            st.info("No scheduling activity yet.")

elif page in MODULES:
    module, output = MODULES[page]
    render_module(page, module)


elif page == "Approval & Publishing":

    st.title(
        "HoD Review Center"
        if role == "hod"
        else "Schedule Publication Center"
    )

    history = get_history()

    approved_ids = {
        item["draft_id"]
        for item in history
        if item["action"] == "Approved"
        and item["role"] == "hod"
    }

    if st.session_state.get("action_message"):
        st.success(st.session_state.pop("action_message"))

    if role == "hod":

        st.caption(
            "Review schedules, approve or reject with comments."
        )

        available = [
            r for r in rows
            if (
                r["status"] == "Pending"
                and r["id"] in submitted_ids
            )
            or r["status"] == "Approved"
        ]

    else:

        st.caption(
            "Publish schedules after authenticated HoD approval."
        )

        available = [
            r for r in rows
            if r["status"] == "Approved"
            and r["id"] in approved_ids and not is_previous(r)
        ]


    available = [
        r for r in available
        if not is_previous(r)
    ]

    st.caption(
        "Older schedules are preserved in history."
    )

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Pending Reviews",
        sum(r["status"] == "Pending" and r["id"] in submitted_ids and not is_previous(r) for r in rows)
    )

    c2.metric(
        "Ready to Publish",
        sum(
            r["status"] == "Approved"
            and r["id"] in approved_ids and not is_previous(r)
            for r in rows
        )
    )

    c3.metric("Published Modules", len(active))

    if role == "admin":

        unsubmitted = [
            r for r in rows
            if r["status"] == "Pending"
            and r["id"] not in submitted_ids
            and not is_previous(r)
        ]

        awaiting = [
            r for r in rows
            if r["status"] == "Pending"
            and r["id"] in submitted_ids
            and not is_previous(r)
        ]

        with st.expander(
            f"Drafts to Submit ({len(unsubmitted)})",
            expanded=bool(unsubmitted)
        ):
            if not unsubmitted:
                st.info("No new drafts to submit.")

            for item in unsubmitted:
                ident_to_submit = item["id"]

                with st.container(border=True):
                    st.write(draft_label(ident_to_submit))

                    notes = st.text_input(
                        "Request notes",
                        key="center_notes_" + ident_to_submit
                    )

                    if st.button(
                        "Request HoD Approval",
                        key="center_request_" + ident_to_submit
                    ):
                        try:
                            request_approval(
                                user["id"],
                                ident_to_submit,
                                notes
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        with st.expander(
            f"Awaiting Approval ({len(awaiting)})",
            expanded=bool(awaiting)
        ):
            if not awaiting:
                st.info("No outstanding approval requests.")

            for item in awaiting:
                st.write(draft_label(item["id"]))

        st.subheader("Ready to Publish")

    if not available:
        st.info("No schedules currently require your action.")

    else:

        options = [r["id"] for r in available]
        target = st.session_state.pop("review_target", None)

        if target and target not in options:
            st.info("This request no longer requires action. Check Approval History.")

        if target in options:
            st.session_state["chosen_review_selection"] = target

        ident = schedule_select(
            "Select schedule",
            list(options),
            "review_selection"
        )

        draft = store.get(ident)

        st.subheader(draft["module"].title())

        if (
            draft["status"] == "Approved"
            and ident not in approved_ids
        ):
            st.warning(
                "Legacy approval: fresh HoD review required."
            )

        show_payload(draft["payload"], draft["module"])

        comments = st.text_area(
            "Review comments"
            if role == "hod"
            else "Publication notes",
            key="comments_" + ident
        )

        def submit_action(action):
            try:
                result = perform_action(
                    user["id"],
                    ident,
                    action,
                    comments
                )

                st.session_state["action_message"] = (
                    result["action"]
                    + " successfully by "
                    + result["performed_by"]
                )

                st.rerun()

            except Exception as exc:
                st.error(str(exc))

        if role == "hod" and draft["status"] == "Approved" and ident in approved_ids:
            if st.button("Return for Correction", disabled=not comments.strip()):
                submit_action("Returned")
        elif role == "hod":

            a, b = st.columns(2)

            if a.button(
                "Approve Schedule",
                type="primary",
                width="stretch"
            ):
                submit_action("Approved")

            if b.button(
                "Reject Schedule",
                width="stretch",
                disabled=not comments.strip()
            ):
                submit_action("Rejected")

        elif role == "admin":

            confirmed = st.checkbox(
                "I confirm publication of this approved schedule."
            )

            if st.button(
                "Publish Schedule",
                type="primary",
                disabled=not confirmed
            ):
                submit_action("Published")

        if draft["module"] == "seating":
            st.download_button(
                "Download Seating PDF",
                pdf_for(ident, store),
                file_name="exam_seating.pdf",
                mime="application/pdf"
            )

        with st.expander("Advanced Version Details"):
            st.write("Schedule Reference:", schedule_ref(ident))
            st.write("Created:", draft["created"])


elif page == "Notifications":

    st.title("🔔 Notifications")
    st.caption(
        "Approval requests, review responses "
        "and publication updates."
    )

    a, b = st.columns(2)
    a.metric("Unread", unread)
    b.metric("Total Notifications", len(notifications))

    if st.button("Refresh Notifications"):
        st.rerun()

    if st.button("Mark All as Read"):
        mark_read(user["id"])
        st.rerun()

    if not notifications:
        st.info("No notifications yet.")

    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    def indian_time(value):
        try:
            return datetime.fromisoformat(value).replace(
                tzinfo=timezone.utc
            ).astimezone(
                ZoneInfo("Asia/Kolkata")
            ).strftime("%d %b %Y, %I:%M %p IST")
        except ValueError:
            return value + " UTC"

    for n in notifications:
        with st.container(border=True):

            st.subheader(
                ("🔵 " if not n["is_read"] else "")
                + n["title"]
            )

            st.write(friendly_text(n["message"]))

            st.caption(
                "From: " + n["sender_name"]
                + " | Schedule: "
                + schedule_ref(n["draft_id"])
            )

            st.caption(
                indian_time(n["created_at"])
                + " | Current status: " + n["status"]
            )

            if not n["is_read"]:
                if st.button(
                    "Mark as Read",
                    key=f"read_{n['id']}"
                ):
                    mark_read(user["id"], n["id"])
                    st.rerun()

            if st.button(
                "Open Approval Center",
                key=f"review_notification_{n['id']}",
                on_click=open_notification,
                args=(n["draft_id"], n["id"])
            ):
                pass


elif page == "Approval History":

    st.title("Approval and Rejection History")

    history = get_history()

    if history:

        df = pd.DataFrame(history)

        visible = df[[
            "module",
            "action",
            "performed_by",
            "role",
            "comments",
            "created_at"
        ]].copy()

        visible.columns = [
            "Module",
            "Action",
            "Performed By",
            "Role",
            "Comments",
            "Date and Time (UTC)"
        ]

        st.dataframe(
            visible,
            hide_index=True,
            width="stretch"
        )

        st.download_button(
            "Download Approval History",
            visible.to_csv(index=False),
            file_name="approval_history.csv",
            mime="text/csv"
        )

        with st.expander("Advanced Audit Details"):
            st.dataframe(df, hide_index=True)

    else:
        st.info("No authenticated review actions recorded yet.")

    st.caption(
        "Older published schedules may not have reviewer history."
    )


elif page == "Final Reports Center":

    from final_reports import render_final_reports

    render_final_reports(
        store,
        user,
        get_history()
    )


elif page == "Data Management":
    from data_management import render
    render(user)
    import db_backup
    db_backup.render(user)

elif page == "AI Assistant":
    if role != "admin":
        st.error("Administrator access required.")
        st.stop()

    st.title("VIIT AI Assistant")
    st.caption("One central AI agent for scheduling operations.")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    if st.button("Clear conversation"):
        st.session_state.messages = []
        st.rerun()

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(friendly_text(message["content"]))

    st.subheader("Quick AI Actions")

    quick_actions = {
        "System Status":
            "Report all six modules using actual database records. Do not generate or modify drafts.",
        "Calendar Report":
            "Inspect the existing academic calendar and report actual warnings. Do not generate drafts.",
        "Timetable Report":
            "Report the active published timetable. Do not generate drafts.",
        "Seating Report":
            "Report the published seating plan and its statistics. Do not generate drafts.",
        "Invigilation Report":
            "Report the published invigilation roster. Do not generate drafts.",
        "Workload Report":
            "Report the active faculty workload and actual warnings. Do not generate drafts."
    }

    quick_prompt = None

    for i in range(0, len(quick_actions), 2):
        cols = st.columns(2)
        for col, (label, query) in zip(
            cols, list(quick_actions.items())[i:i+2]
        ):
            with col:
                if st.button(
                    label,
                    key="quick_" + label,
                    width="stretch"
                ):
                    quick_prompt = query

    typed_prompt = st.chat_input(
        "Ask your scheduling assistant..."
    )
    prompt = quick_prompt or typed_prompt

    if prompt:
        st.session_state.messages.append({
            "role": "user",
            "content": prompt
        })

        with st.chat_message("user"):
            st.write(prompt)

        with st.chat_message("assistant"):
            try:
                from agent import build_agent

                with st.spinner("AI agent is processing..."):
                    result = build_agent().invoke(
                        {
                            "messages":
                            st.session_state.messages
                        },
                        config={"recursion_limit": 24}
                    )

                content = result["messages"][-1].content

                if isinstance(content, list):
                    content = "\n".join(
                        x.get("text", "")
                        for x in content
                        if isinstance(x, dict)
                    )

            except Exception as e:
                content = (
                    f"Agent execution failed: "
                    f"{type(e).__name__}. "
                    "Check credentials and terminal logs."
                )

            st.write(friendly_text(content))

        st.session_state.messages.append({
            "role": "assistant",
            "content": content
        })

