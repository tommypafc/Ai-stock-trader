
import streamlit as st
from supabase import create_client


def require_login():

    if "supabase_client" not in st.session_state:
        st.session_state["supabase_client"] = create_client(
            st.secrets["SUPABASE_URL"],
            st.secrets["SUPABASE_KEY"]
        )

    client = st.session_state["supabase_client"]

    if st.session_state.get("logged_in"):

        try:
            user = client.auth.get_user()

            if user.user is None:
                raise ValueError("Invalid session")

        except Exception:
            st.session_state.clear()
            st.rerun()

        if st.sidebar.button("Log out"):
            try:
                client.auth.sign_out()
            finally:
                st.session_state.clear()
                st.rerun()

        return client

    st.title("AI Trader")
    st.subheader("Private account login")

    with st.form("login_form", clear_on_submit=True):

        email = st.text_input("Email address")
        password = st.text_input(
            "Password", type="password"
        )

        submitted = st.form_submit_button(
            "Log in", type="primary"
        )

    if submitted:

        try:
            response = client.auth.sign_in_with_password({
                "email": email.strip(),
                "password": password
            })

            if response.session is None:
                raise ValueError("Login failed")

            portfolio = client.table("portfolio").select(
                "id"
            ).eq("id", 1).execute()

            if not portfolio.data:
                client.auth.sign_out()
                st.error("Account not authorised.")
                st.stop()

            st.session_state["logged_in"] = True
            st.rerun()

        except Exception:
            st.error(
                "Login failed or database access denied."
            )

    st.stop()
