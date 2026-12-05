"""Tailor. — Job Application Copilot (Streamlit entry point).

A small router over st.session_state.stage; each stage lives in ui/components.py.
"""
import streamlit as st

from ui import components as ui

st.set_page_config(page_title="Tailor. — job application copilot", page_icon=":material/checkroom:",
                   layout="wide")
ui.inject_css()
ui.init_state()
ui.sidebar()

stage = st.session_state.stage
if stage == "upload":
    ui.upload_stage()
elif stage == "running":
    ui.running_stage()
elif stage == "review":
    ui.review_stage()
else:
    ui.results_stage()
