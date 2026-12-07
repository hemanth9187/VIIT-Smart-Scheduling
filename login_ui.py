import streamlit as st
from auth import (
    authenticate, connect, reset_account_password,
    lockout_remaining, MIN_PASSWORD_LENGTH,
    demo_mode, demo_account
)


def _demo_entry():
    """Demo mode: one click per role, no passwords."""
    st.info("Demo mode: choose a role to explore the system. No password needed.")

    admin_col, hod_col = st.columns(2)
    chosen = None
    with admin_col:
        if st.button("🛠️ Enter as Administrator", type="primary", width="stretch"):
            chosen = "admin"
        st.caption("Generate drafts, request approval, publish.")
    with hod_col:
        if st.button("✅ Enter as Head of Department", type="primary", width="stretch"):
            chosen = "hod"
        st.caption("Review drafts, approve or reject.")

    if chosen:
        account = demo_account(chosen)
        if account:
            st.session_state.clear()
            st.session_state["authenticated_user"] = account
            st.rerun()
        st.error("Demo account not available. Restart the app.")


def _wait_text(seconds):
    minutes = max(1, (seconds + 59) // 60)
    return f"{minutes} minute{'s' if minutes != 1 else ''}"

def require_login():
    user = st.session_state.get("authenticated_user")

    if user:
        with connect() as conn:
            current = conn.execute(
                "SELECT id, username, full_name, role, faculty_id "
                "FROM users WHERE id = ? AND active = 1",
                (user["id"],)
            ).fetchone()

        if current:
            user = dict(current)
            st.session_state["authenticated_user"] = user

            with st.sidebar:
                st.success("Signed in")
                st.write(user["full_name"])
                st.caption(
                    "Administrator"
                    if user["role"] == "admin"
                    else "Head of Department"
                )

                if st.button(
                    "Switch role" if demo_mode() else "Logout",
                    width="stretch"
                ):
                    st.session_state.clear()
                    st.rerun()

            return user

        st.session_state.clear()
        st.rerun()

    st.markdown("""
    <style>
    [data-testid="stSidebar"] {
        display: none;
    }
    </style>
    """, unsafe_allow_html=True)

    left, center, right = st.columns([1, 2, 1])

    with center:
        st.title("🎓 VIIT Smart Scheduling")
        st.caption("Academic Administration Portal")

        if demo_mode():
            with st.container(border=True):
                st.subheader("Welcome")
                _demo_entry()
            st.caption("VIIT Academic Administration System")
            st.stop()

        with st.container(border=True):
            st.subheader("Welcome Back")

            role = st.radio(
                "Select your portal",
                ["Administrator", "Head of Department"],
                horizontal=True
            )

            with st.form("login_form"):
                username = st.text_input("Username")
                password = st.text_input(
                    "Password", type="password"
                )

                submitted = st.form_submit_button(
                    "Sign In",
                    type="primary",
                    width="stretch"
                )

            if submitted:
                wait = lockout_remaining("login:" + (username or "").strip().lower())
                if wait:
                    st.error(
                        "Too many failed sign-in attempts. "
                        f"Try again in {_wait_text(wait)}."
                    )
                    st.stop()

                account = authenticate(username, password)

                expected = (
                    "admin"
                    if role == "Administrator"
                    else "hod"
                )

                if account and account["role"] == expected:
                    st.session_state.clear()
                    st.session_state[
                        "authenticated_user"
                    ] = account
                    st.rerun()
                else:
                    st.error(
                        "Incorrect credentials or selected portal."
                    )


        with st.expander("Forgot Password?"):
            st.caption("Reset your password using your recovery code.")

            with st.form("password_reset_form", clear_on_submit=True):

                portal = st.selectbox(
                    "Select Account",
                    ["Administrator", "Head of Department"]
                )

                reset_role = (
                    "admin" if portal == "Administrator" else "hod"
                )

                recovery = st.text_input(
                    "Recovery Code",
                    type="password"
                )

                new_password = st.text_input(
                    f"New Password (minimum {MIN_PASSWORD_LENGTH} characters)",
                    type="password"
                )

                confirm_password = st.text_input(
                    "Confirm Password",
                    type="password"
                )

                submitted_reset = st.form_submit_button(
                    "Reset Password",
                    type="primary",
                    width="stretch"
                )

            if submitted_reset:
                reset_wait = lockout_remaining("reset:" + reset_role)
                if reset_wait:
                    st.error(
                        "Too many failed recovery attempts. "
                        f"Try again in {_wait_text(reset_wait)}."
                    )

                elif len(new_password) < MIN_PASSWORD_LENGTH:
                    st.error(f"Minimum {MIN_PASSWORD_LENGTH} characters required.")

                elif new_password != confirm_password:
                    st.error("Passwords do not match.")

                elif reset_account_password(
                    reset_role,
                    reset_role,
                    recovery,
                    new_password
                ):
                    st.success(
                        "Password reset successful. Please sign in."
                    )

                else:
                    st.error("Password reset failed. Check your recovery code.")

        st.caption("VIIT Academic Administration System")

    st.stop()
