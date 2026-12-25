
import os
import streamlit as st

_HEADLESS = False
_RUNTIME_STATE = {}


def enable_headless():
    global _HEADLESS
    _HEADLESS = True
    _RUNTIME_STATE.clear()


def is_headless():
    return _HEADLESS


def get_state():
    if _HEADLESS:
        return _RUNTIME_STATE

    return st.session_state


def get_secret(name):

    if _HEADLESS:
        value = os.environ.get(name)

    else:
        value = st.secrets.get(name)

    if not value:
        raise ValueError(
            f"Missing configuration: {name}"
        )

    return value


def has_secret(name):

    try:
        get_secret(name)
        return True

    except ValueError:
        return False
