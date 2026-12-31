import json
import threading
import time
from collections import deque

import av
import cv2
import mediapipe as mp
import streamlit as st
import streamlit.components.v1 as components
from streamlit_webrtc import RTCConfiguration, WebRtcMode, webrtc_streamer

# ── Page setup ───────────────────────────────────────────────────
st.set_page_config(
    page_title="Sign Language Recognition",
    page_icon="✋",
    layout="wide",
)

# ── Palette / constants ──────────────────────────────────────────
BG = "#0D1117"
PANEL = "#161B22"
BORDER = "#30363D"
ACCENT = "#1D9E75"
TEXT_PRI = "#E6EDF3"
TEXT_SEC = "#8B949E"

GESTURE_COLORS = {
    "Hello": "#5DCAA5",
    "Yes": "#7B8FE0",
    "No": "#E05D5D",
    "Thank You": "#E0A85D",
    "Help": "#C07BE0",
}
GESTURE_EMOJI = {"Hello": "🖐", "Yes": "👍", "No": "✊", "Thank You": "✌️", "Help": "🤚"}
GESTURE_HINT = {
    "Hello": "Open palm",
    "Yes": "Thumbs up",
    "No": "Fist",
    "Thank You": "Victory sign",
    "Help": "Four fingers, thumb down",
}

HOLD_THRESH = 18  # frames the gesture must be held before it is confirmed

RTC_CONFIG = RTCConfiguration(
    {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}
)

st.markdown(
    f"""
    <style>
    .stApp {{ background:{BG}; color:{TEXT_PRI}; }}
    header[data-testid="stHeader"] {{ background:transparent; }}
    .card {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:10px;
             padding:12px 14px; margin-bottom:12px; }}
    .section {{ color:{TEXT_SEC}; font-weight:700; font-size:0.85rem; margin:6px 0 4px 2px; }}
    .big {{ font-size:1.6rem; font-weight:700; min-height:2.4rem; word-wrap:break-word; }}
    .grow {{ display:flex; align-items:center; gap:10px; padding:8px 10px;
             border-radius:8px; margin:3px 0; background:{PANEL}; }}
    .grow.active {{ background:#1A2E25; }}
    .grow .name {{ font-weight:700; }}
    .grow .sub {{ color:{TEXT_SEC}; font-size:0.75rem; }}
    .hrow {{ display:flex; gap:10px; padding:2px 0; font-size:0.9rem; }}
    .hrow .ts {{ color:{TEXT_SEC}; width:70px; }}
    .badge {{ background:#1D2D1E; color:{ACCENT}; border-radius:6px;
              padding:2px 10px; font-size:0.75rem; font-weight:700; }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ── Gesture recognition ──────────────────────────────────────────
def fingers_up(lm, handedness="Right"):
    """Return [thumb, index, middle, ring, pinky] — 1 if the finger is up."""
    tips = [4, 8, 12, 16, 20]
    dip = [3, 7, 11, 15, 19]

    up = []
    # Thumb: horizontal comparison, mirrored for the left hand
    if handedness == "Left":
        thumb_up = lm[tips[0]].x > lm[dip[0]].x
    else:
        thumb_up = lm[tips[0]].x < lm[dip[0]].x
    up.append(1 if thumb_up else 0)

    # Other fingers: tip above the joint below it
    for i in range(1, 5):
        up.append(1 if lm[tips[i]].y < lm[dip[i]].y else 0)
    return up


def classify_gesture(lm, handedness="Right"):
    up = fingers_up(lm, handedness)
    total = sum(up)

    if total == 5:
        return "Hello", "Open palm"
    if total == 0:
        return "No", "Fist"
    if up == [1, 0, 0, 0, 0]:
        return "Yes", "Thumbs up"
    if up == [0, 1, 1, 0, 0]:
        return "Thank You", "Victory sign"
    if up == [0, 1, 1, 1, 1]:
        return "Help", "Raised hand"
    return None, None


# ── Video processor (runs in a background thread) ────────────────
class GestureProcessor:
    def __init__(self):
        self.mp_hands = mp.solutions.hands
        self.mp_draw = mp.solutions.drawing_utils
        self.mp_styles = mp.solutions.drawing_styles
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.6,
        )

        self.lock = threading.Lock()
        self.paused = False

        self.gesture = None
        self.gesture_type = None
        self.last_gesture = None
        self.hold = 0
        self.last_spoken = ""
        self.speak_id = 0       # increments each time a gesture is confirmed
        self.speak_text = ""
        self.sentence = []
        self.history = deque(maxlen=8)
        self.fps_times = deque(maxlen=30)
        self.fps = 0.0

    # -- state helpers used by the UI thread --
    def snapshot(self):
        with self.lock:
            return {
                "gesture": self.gesture,
                "gesture_type": self.gesture_type,
                "progress": max(0, min(100, int(self.hold / HOLD_THRESH * 100))),
                "fps": self.fps,
                "sentence": list(self.sentence),
                "history": list(self.history),
                "speak_id": self.speak_id,
                "speak_text": self.speak_text,
            }

    def undo(self):
        with self.lock:
            if self.sentence:
                self.sentence.pop()

    def clear(self):
        with self.lock:
            self.sentence.clear()
            self.history.clear()

    # -- gesture hold / confirm logic --
    def _update_gesture(self, gesture, gtype):
        with self.lock:
            if gesture == self.last_gesture:
                self.hold += 1
            else:
                self.hold = 0
                self.last_gesture = gesture
            self.gesture, self.gesture_type = gesture, gtype

            if gesture and self.hold == HOLD_THRESH:
                if gesture != self.last_spoken:
                    self.last_spoken = gesture
                    self.speak_text = gesture
                    self.speak_id += 1
                    self.sentence.append(gesture)
                    self.history.appendleft((time.strftime("%H:%M:%S"), gesture))
                self.hold = -10  # cooldown so it doesn't re-trigger instantly

            if gesture is None:
                # allow the same gesture to be spoken again after the hand leaves
                self.last_spoken = ""

    def _draw_overlay(self, frame, gesture):
        h, w = frame.shape[:2]
        if gesture:
            hx = GESTURE_COLORS.get(gesture, "#5DCAA5")
            r, g, b = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
            overlay = frame.copy()
            cv2.rectangle(overlay, (10, 10), (340, 60), (23, 17, 13), -1)
            cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)
            cv2.putText(frame, gesture, (20, 48), cv2.FONT_HERSHEY_SIMPLEX,
                        1.3, (b, g, r), 2, cv2.LINE_AA)  # BGR

        c, lw, size = (117, 158, 29), 2, 24  # BGR of the accent colour
        for (x, y) in [(8, 8), (w - 8, 8), (8, h - 8), (w - 8, h - 8)]:
            sx = 1 if x < w // 2 else -1
            sy = 1 if y < h // 2 else -1
            cv2.line(frame, (x, y), (x + sx * size, y), c, lw)
            cv2.line(frame, (x, y), (x, y + sy * size), c, lw)

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        img = frame.to_ndarray(format="bgr24")
        img = cv2.flip(img, 1)

        if self.paused:
            return av.VideoFrame.from_ndarray(img, format="bgr24")

        now = time.time()
        with self.lock:
            self.fps_times.append(now)
            if len(self.fps_times) >= 2:
                span = self.fps_times[-1] - self.fps_times[0]
                if span > 0:
                    self.fps = (len(self.fps_times) - 1) / span

        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb)

        gesture, gtype = None, None
        if results.multi_hand_landmarks:
            for i, hand_lm in enumerate(results.multi_hand_landmarks):
                self.mp_draw.draw_landmarks(
                    img,
                    hand_lm,
                    self.mp_hands.HAND_CONNECTIONS,
                    self.mp_styles.get_default_hand_landmarks_style(),
                    self.mp_styles.get_default_hand_connections_style(),
                )
                label = "Right"
                if results.multi_handedness:
                    label = results.multi_handedness[i].classification[0].label
                gesture, gtype = classify_gesture(hand_lm.landmark, label)

        self._update_gesture(gesture, gtype)
        self._draw_overlay(img, gesture)
        return av.VideoFrame.from_ndarray(img, format="bgr24")


# ── HTML renderers ───────────────────────────────────────────────
def render_gestures(active):
    rows = []
    for name, emoji in GESTURE_EMOJI.items():
        color = GESTURE_COLORS[name]
        dot = f'<span style="color:{color}">●</span>' if name == active else ""
        cls = "grow active" if name == active else "grow"
        rows.append(
            f'<div class="{cls}"><span style="font-size:1.4rem">{emoji}</span>'
            f'<div style="flex:1"><div class="name">{name}</div>'
            f'<div class="sub">{GESTURE_HINT[name]}</div></div>{dot}</div>'
        )
    return "".join(rows)


def render_history(history):
    if not history:
        return f'<div class="card" style="color:{TEXT_SEC}">No detections yet</div>'
    rows = "".join(
        f'<div class="hrow"><span class="ts">{ts}</span>'
        f'<span>{GESTURE_EMOJI.get(g, "")}</span>'
        f'<span style="color:{GESTURE_COLORS.get(g, TEXT_PRI)};font-weight:700">{g}</span></div>'
        for ts, g in history
    )
    return f'<div class="card">{rows}</div>'


def speak_js(text):
    """Speak in the user's browser (server-side pyttsx3 can't play audio to a remote user)."""
    components.html(
        f"""
        <script>
        try {{
            const synth = (window.parent && window.parent.speechSynthesis) || window.speechSynthesis;
            const u = new SpeechSynthesisUtterance({json.dumps(text)});
            u.rate = 0.95; u.volume = 1.0;
            synth.speak(u);
        }} catch (e) {{ console.log(e); }}
        </script>
        """,
        height=0,
    )


# ── Header ───────────────────────────────────────────────────────
h1, h2 = st.columns([4, 1])
with h1:
    st.markdown(
        f"## ✋ Sign Language Recognition &nbsp;<span class='badge'>● LIVE</span>",
        unsafe_allow_html=True,
    )
fps_ph = h2.empty()

# ── Layout ───────────────────────────────────────────────────────
cam_col, side_col = st.columns([3, 1.2], gap="large")

with cam_col:
    ctx = webrtc_streamer(
        key="sign-language",
        mode=WebRtcMode.SENDRECV,
        rtc_configuration=RTC_CONFIG,
        video_processor_factory=GestureProcessor,
        media_stream_constraints={
            "video": {"width": {"ideal": 640}, "height": {"ideal": 480}},
            "audio": False,
        },
        async_processing=True,
    )

    gesture_ph = st.empty()
    progress_ph = st.empty()

    c1, c2, c3 = st.columns([1, 1, 2])
    paused = c1.toggle("⏸ Pause", value=False)
    speak_on = c2.toggle("🔊 Voice", value=True)
    status_ph = c3.empty()
    st.caption("Hold a gesture steady for about 0.6 s to confirm it. "
               "To restart the camera, press STOP then START.")

with side_col:
    st.markdown('<div class="section">📝 Detected text</div>', unsafe_allow_html=True)
    text_ph = st.empty()
    b1, b2 = st.columns(2)
    undo_clicked = b1.button("⌫ Undo", use_container_width=True)
    clear_clicked = b2.button("✕ Clear", use_container_width=True)

    st.markdown('<div class="section">🤟 Gestures</div>', unsafe_allow_html=True)
    gestures_ph = st.empty()

    st.markdown('<div class="section">🕑 Recent detections</div>', unsafe_allow_html=True)
    history_ph = st.empty()

tts_ph = st.empty()

# Static (not-yet-streaming) placeholders
gestures_ph.markdown(render_gestures(None), unsafe_allow_html=True)
history_ph.markdown(render_history([]), unsafe_allow_html=True)
text_ph.markdown('<div class="card big">&nbsp;</div>', unsafe_allow_html=True)

# ── Live update loop ─────────────────────────────────────────────
if "last_speak_id" not in st.session_state:
    st.session_state.last_speak_id = 0

if ctx.state.playing and ctx.video_processor:
    proc = ctx.video_processor
    proc.paused = paused

    if undo_clicked:
        proc.undo()
    if clear_clicked:
        proc.clear()

    status_ph.markdown("⏸ Paused" if paused else "📷 Camera running")

    while ctx.state.playing:
        snap = proc.snapshot()
        g = snap["gesture"]

        fps_ph.markdown(
            f"<div style='text-align:right;color:{TEXT_SEC};padding-top:1.2rem'>"
            f"{snap['fps']:.0f} fps</div>",
            unsafe_allow_html=True,
        )

        if g:
            col = GESTURE_COLORS.get(g, ACCENT)
            gesture_ph.markdown(
                f"<div class='card'><span style='font-size:1.8rem;font-weight:700;color:{col}'>"
                f"{GESTURE_EMOJI[g]} {g}</span><br>"
                f"<span style='color:{TEXT_SEC}'>{snap['gesture_type'] or ''}</span></div>",
                unsafe_allow_html=True,
            )
        else:
            gesture_ph.markdown(
                f"<div class='card'><span style='font-size:1.8rem;font-weight:700;color:{TEXT_SEC}'>"
                f"No hand detected</span><br><span style='color:{TEXT_SEC}'>Show a hand gesture</span></div>",
                unsafe_allow_html=True,
            )
        progress_ph.progress(snap["progress"], text="Hold progress")

        sentence_txt = " · ".join(snap["sentence"]) or "&nbsp;"
        text_ph.markdown(f'<div class="card big">{sentence_txt}</div>', unsafe_allow_html=True)
        gestures_ph.markdown(render_gestures(g), unsafe_allow_html=True)
        history_ph.markdown(render_history(snap["history"]), unsafe_allow_html=True)

        # Speak newly confirmed gestures in the browser
        if snap["speak_id"] != st.session_state.last_speak_id:
            st.session_state.last_speak_id = snap["speak_id"]
            if speak_on:
                with tts_ph:
                    speak_js(snap["speak_text"])

        time.sleep(0.15)
else:
    status_ph.markdown("Click **START** above and allow camera access.")