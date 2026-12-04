import streamlit as st
from auth import authenticate, connect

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

        st.caption("VIIT Academic Administration System")

    st.stop()
