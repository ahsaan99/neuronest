import streamlit as st
import food_safety


def render():
    st.title("🍎 Food Safety Assistant")
    st.caption("Check food photos and ingredient labels.")

    food_safety.run_app(use_sidebar=False)