import streamlit as st

def render():
    st.title("👁️ Neuronest Vision AI")
    st.write("Welcome to the Vision AI module.")

    st.info("Vision AI is ready.")

    uploaded = st.file_uploader(
        "Upload an image",
        type=["jpg", "jpeg", "png"]
    )0

    if uploaded:
        st.image(uploaded, use_container_width=True)