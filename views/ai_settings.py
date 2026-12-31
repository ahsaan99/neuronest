"""Optional local AI settings (Ollama-compatible server on this computer)."""
import streamlit as st
import ai_service as ai
import database as db
import ui


def _check(cfg):
    st.session_state["ai_status"] = ai.check_server(cfg)


def render():
    s = db.get_settings()
    cfg = ai.resolve_config(s)
    st.title("🤖 Optional Local AI")
    st.write("NeuroX works fully without AI. If you want, it can ask a model running on "
             "**this computer** (through Ollama) to suggest task steps or sort a brain dump.")
    with st.container(border=True):
        st.markdown("**Privacy**")
        st.markdown("- AI is **off** until you turn it on here.\n"
                    "- Text is only sent when you press an AI button, and only to the address "
                    "below, which must be on this computer (localhost).\n"
                    "- Nothing is sent to the cloud. No API key is needed or stored.\n"
                    "- Suggestions are drafts. You review and edit everything before it is saved.")
    with st.form("ai_form"):
        enabled = st.checkbox("Turn on optional local AI", value=s["ai_enabled"],
                              help="Adds “Suggest with AI” buttons to Task Breakdown and Brain Dump.")
        url = st.text_input("Ollama address", value=s["ai_url"], placeholder=ai.DEFAULT_URL,
                            help="Leave blank to use OLLAMA_HOST or http://localhost:11434.")
        model = st.text_input("Model name (optional)", value=s["ai_model"],
                              placeholder="e.g. qwen2.5-coder:3b",
                              help="Leave blank to pick an installed model automatically "
                                   "(or use the OLLAMA_MODEL environment variable).")
        saved = st.form_submit_button("Save AI settings", type="primary")
    if saved:
        if url.strip() and not ai.is_local_url(url):
            ui.flash("warning", "That address is not on this computer. For your privacy only "
                                "localhost addresses are allowed. Nothing was saved.")
        else:
            try:
                db.set_setting("ai_enabled", enabled)
                db.set_setting("ai_url", url.strip())
                db.set_setting("ai_model", model.strip())
                ui.flash("success", "AI settings saved.")
            except ValueError as err:
                ui.flash("warning", str(err))
        st.rerun()

    st.subheader("Check the connection")
    st.caption(f"Currently using address {cfg.url} and "
               f"{'model ' + cfg.model if cfg.model else 'an automatically chosen model'}.")
    st.button("Check AI server", key="ai_check", on_click=_check, args=(cfg,))
    status = st.session_state.get("ai_status")
    if status is not None:
        if not status.running:
            st.warning(status.error + " NeuroX keeps working without AI.")
        else:
            st.success(f"The AI server is running. Installed models: "
                       f"{', '.join(status.models) if status.models else 'none yet'}.")
            try:
                st.info(f"Model that would be used: {ai.choose_model(cfg.model, status.models)}")
            except ai.AIError as err:
                st.warning(str(err))
    with st.expander("How to set up Ollama on Windows"):
        st.markdown(
            "1. Install Ollama from ollama.com (needs internet once).\n"
            "2. In PowerShell: `ollama pull qwen2.5-coder:3b`\n"
            "3. Ollama starts a local server at http://localhost:11434.\n"
            "4. Come back here, tick “Turn on optional local AI”, save, and press "
            "“Check AI server”.\n\n"
            "Optional environment variables: `OLLAMA_HOST` and `OLLAMA_MODEL`. Saved settings "
            "take priority over them.")
