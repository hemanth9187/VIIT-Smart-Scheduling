import streamlit as st
from auth import authenticate, connect, reset_account_password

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

                if st.button("Logout", width="stretch"):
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
                    "New Password (minimum 6 characters)",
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
                if len(new_password) < 6:
                    st.error("Minimum 6 characters required.")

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
