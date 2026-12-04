from auth import connect


def perform_action(user_id, draft_id, action, comments=""):

    permissions = {
        "Approved": "hod",
        "Rejected": "hod",
        "Returned": "hod",
        "Published": "admin"
    }

    if action not in permissions:
        raise ValueError("Invalid action.")

    comments = str(comments).strip()

    if action in ("Rejected", "Returned") and not comments:
        raise ValueError("Correction or rejection reason is required.")

    with connect() as conn:

        conn.execute("BEGIN IMMEDIATE")

        user = conn.execute(
            "SELECT id, full_name, role FROM users "
            "WHERE id = ? AND active = 1",
            (user_id,)
        ).fetchone()

        if not user:
            raise PermissionError("Invalid account.")

        if user["role"] != permissions[action]:
            raise PermissionError("Permission denied.")

        draft = conn.execute(
            "SELECT id, module, status, payload FROM drafts WHERE id = ?",
            (draft_id,)
        ).fetchone()

        if not draft:
            raise ValueError("Schedule not found.")

        # MANDATORY ADMIN APPROVAL REQUEST
        from notification_service import ensure_tables
        ensure_tables(conn)

        request = conn.execute("""
            SELECT r.draft_id
            FROM approval_requests r
            JOIN users u ON u.id=r.requested_by
            WHERE r.draft_id=?
            AND u.role='admin'
        """, (draft_id,)).fetchone()

        if action in ("Approved", "Rejected", "Published"):
            if not request:
                raise ValueError(
                    "Administrator approval request required. "
                    "Generate and submit a new schedule if needed."
                )

        previous = conn.execute(
            "SELECT id FROM approval_history "
            "WHERE draft_id = ? AND action = 'Approved'",
            (draft_id,)
        ).fetchone()

        if action in ("Approved", "Rejected"):

            legacy = (
                draft["status"] == "Approved"
                and not previous
            )

            if draft["status"] != "Pending" and not legacy:
                raise ValueError("Schedule already reviewed.")

        if action == "Returned" and draft["status"] != "Approved":
            raise ValueError("Only unpublished approved schedules can be returned.")

        if action == "Published":

            if draft["status"] != "Approved":
                raise ValueError("HoD approval required.")

            if not previous:
                raise ValueError("Fresh HoD approval required.")


            # OUTDATED DRAFT PROTECTION
            stale = conn.execute(
                """
                SELECT active.id
                FROM finals f
                JOIN drafts active
                    ON active.id = f.draft_id
                JOIN drafts candidate
                    ON candidate.id = ?
                WHERE f.module = ?
                  AND active.id != candidate.id
                  AND (
                      active.created > candidate.created
                      OR (
                          active.created = candidate.created
                          AND active.rowid > candidate.rowid
                      )
                  )
                """,
                (draft_id, draft["module"])
            ).fetchone()

            if stale:
                raise ValueError(
                    "Outdated draft: a newer version is "
                    "already published. Generate and approve "
                    "a fresh draft before publication."
                )

            from datasets import load_data
            from validation import publication_errors
            import json
            errors = publication_errors(draft['module'], json.loads(draft['payload']), load_data(), conn)
            if errors:
                raise ValueError('; '.join(errors))
            conn.execute(
                """
                INSERT INTO finals (module, draft_id)
                VALUES (?, ?)
                ON CONFLICT(module)
                DO UPDATE SET draft_id = excluded.draft_id
                """,
                (draft["module"], draft_id)
            )

        conn.execute(
            "UPDATE drafts SET status = ? WHERE id = ?",
            (action, draft_id)
        )

        conn.execute(
            """
            INSERT INTO approval_history
            (draft_id, user_id, action, comments)
            VALUES (?, ?, ?, ?)
            """,
            (draft_id, user_id, action, comments)
        )


        # NOTIFICATION INTEGRATION
        from notification_service import record_action
        record_action(
            conn, user, draft, action, comments
        )

    return {
        "success": True,
        "action": action,
        "performed_by": user["full_name"],
        "module": draft["module"]
    }


def get_history():

    with connect() as conn:

        rows = conn.execute(
            """
            SELECT
                h.draft_id,
                d.module,
                h.action,
                u.full_name AS performed_by,
                u.username,
                u.role,
                h.comments,
                h.created_at
            FROM approval_history h
            JOIN users u ON u.id = h.user_id
            JOIN drafts d ON d.id = h.draft_id
            ORDER BY h.id DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]

