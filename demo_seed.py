"""Demo mode: make sure every module has a published schedule.

Streamlit Community Cloud starts with an empty database after a restart.
In demo mode this fills it, once per process, by running the normal
workflow for each module that has no published schedule yet:
generate -> Administrator requests approval -> HoD approves -> Administrator
publishes. Every step goes through the same services and checks as the UI
and is recorded in the approval history, marked as an automatic demo setup.
Turn it off with VIIT_DEMO_SEED=false.
"""
import os
import threading

ORDER = ["calendar", "seating", "roster", "timetable", "workload"]
NOTE = "Automatic demo setup"
_lock = threading.Lock()
_done = False


def seed_enabled():
    return os.getenv("VIIT_DEMO_SEED", "true").strip().lower() not in ("0", "false", "no", "off")


def _user_id(conn, role):
    row = conn.execute(
        "SELECT id FROM users WHERE username = ? AND role = ? AND active = 1", (role, role)
    ).fetchone()
    return row["id"] if row else None


def seed_demo(store):
    """Publish any missing module. Returns a list of messages (one per module)."""
    global _done
    if _done or not seed_enabled():
        return []
    with _lock:
        if _done:
            return []
        from approval_service import perform_action
        from auth import connect
        from modules import run
        from notification_service import initialize as init_notifications, request_approval, requested_ids
        from schedule_refs import reference_map

        init_notifications()
        with connect() as conn:
            admin, hod = _user_id(conn, "admin"), _user_id(conn, "hod")
        if not admin or not hod:
            return ["Demo accounts missing; skipped demo setup."]

        messages = []
        for module in ORDER:
            if store.final(module):
                continue
            try:
                with store.connect() as conn:
                    approved = conn.execute(
                        "SELECT id FROM drafts WHERE module = ? AND status = 'Approved' "
                        "ORDER BY created DESC, rowid DESC LIMIT 1", (module,)
                    ).fetchone()
                if approved:
                    draft_id = approved["id"]
                else:
                    result = run(module, store)
                    draft_id = result.get("draft_id")
                    if not draft_id:
                        messages.append(f"{module}: {result.get('error') or result.get('summary_text', 'not generated')}")
                        continue
                    if draft_id not in requested_ids():
                        request_approval(admin, draft_id, NOTE)
                    perform_action(hod, draft_id, "Approved", NOTE)
                perform_action(admin, draft_id, "Published", NOTE)
                messages.append(f"{module}: published")
            except Exception as exc:  # keep the app usable even if one module fails
                messages.append(f"{module}: {exc}")
        reference_map(store)
        _done = True
        return messages
