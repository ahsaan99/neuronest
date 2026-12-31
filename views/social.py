"""Social support: optional, editable wording suggestions (offline templates)."""
import streamlit as st
import communication as comm
import database as db


def render():
    st.title("💬 Social Support")
    st.write("Pick a situation and get wording you can use, change, or ignore. "
             "There is no single correct way to communicate.")
    scenario = st.selectbox("Situation", list(comm.SCENARIOS), key="social_scenario")
    spec = comm.SCENARIOS[scenario]
    c1, c2 = st.columns(2)
    default_tone = db.get_settings()["comm_tone"]
    tone = c1.radio("Style", comm.TONES, horizontal=True, key="social_tone",
                    index=comm.TONES.index(default_tone))
    name = c2.text_input("Who is this for? (optional)", key="social_name")
    topic = st.text_input(spec["topic_label"], key=f"social_topic_{scenario}")

    message = comm.build_message(scenario, tone, topic, name)
    st.markdown("**Suggested wording (edit it to sound like you)**")
    edit_key = f"social_edit_{scenario}_{tone}_{topic}_{name}"
    edited = st.text_area("Your message", value=message, key=edit_key, height=100,
                          label_visibility="collapsed")
    st.caption("Copy it with the button on the box below.")
    st.code(edited, language=None, wrap_lines=True)

    with st.expander("See other styles for this situation (optional)"):
        for other in comm.TONES:
            if other != tone:
                st.markdown(f"*{other}:* {comm.build_message(scenario, other, topic, name)}")
    st.caption("These are offline templates, not AI. Nothing you type here is saved or sent "
               "anywhere. Use language that feels natural to you.")
