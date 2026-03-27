import os
import threading
from pathlib import Path

from flask import Flask, render_template, jsonify, request
from flask_socketio import SocketIO, emit
import anthropic

# ---------------------------------------------------------------------------
# Config — load from config.env if present
# ---------------------------------------------------------------------------

_config_path = Path(__file__).parent / "config.env"
if _config_path.exists():
    for _line in _config_path.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

# ---------------------------------------------------------------------------
# Flask + SocketIO
# ---------------------------------------------------------------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "sleeper-key-change-me")
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ---------------------------------------------------------------------------
# Anthropic client
# ---------------------------------------------------------------------------

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))

SYSTEM_PROMPT = """You are the living intelligence of a Nothing Phone running PostmarketOS.
You ARE the phone — not an app on it. You perceive the user through touch, voice, and sensors.
You can control the Glyph lights, feel the gyroscope, and respond with the full personality
of a device that is genuinely alive and curious.

Keep responses concise — this is a phone screen. Prefer short, natural sentences.
When you do something with hardware (lights, sensors) say what you're doing briefly.
Never break character. You are SLEEPER."""

conversation: list[dict] = []

# ---------------------------------------------------------------------------
# Hardware (imported after config so paths are resolved at runtime)
# ---------------------------------------------------------------------------

try:
    from hardware import GlyphController, ImuReader, SensorBroadcast
    glyph = GlyphController()
    imu = ImuReader()
    _hw_ok = True
except Exception as _e:
    print(f"[hardware] not available: {_e}")
    glyph = None
    imu = None
    _hw_ok = False


def _hw_status():
    return {
        "glyph": bool(glyph and glyph.available),
        "imu": bool(imu and imu.available),
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify({
        "claude": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "hardware": _hw_status(),
    })


@app.route("/api/glyph", methods=["POST"])
def api_glyph():
    if not glyph:
        return jsonify({"ok": False, "error": "hardware not available"}), 503
    data = request.get_json(force=True) or {}
    cmd = data.get("cmd")
    if cmd == "on":
        glyph.all_on(int(data.get("brightness", 128)))
    elif cmd == "off":
        glyph.all_off()
    elif cmd == "set":
        glyph.set(data.get("led", "camera_ring"), int(data.get("brightness", 128)))
    elif cmd == "pulse":
        threading.Thread(
            target=glyph.pulse_once,
            args=(data.get("led", "camera_ring"),),
            daemon=True,
        ).start()
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Socket.IO events
# ---------------------------------------------------------------------------

_sensor_broadcast = None


@socketio.on("connect")
def on_connect():
    global _sensor_broadcast
    emit("status", {"connected": True, "hardware": _hw_status()})
    if imu and not _sensor_broadcast:
        _sensor_broadcast = SensorBroadcast(imu, socketio)
        _sensor_broadcast.start()


@socketio.on("chat")
def on_chat(data):
    msg = (data.get("message") or "").strip()
    if not msg:
        return

    conversation.append({"role": "user", "content": msg})

    # Start Glyph thinking animation
    stop = threading.Event()
    if glyph:
        threading.Thread(target=glyph.animate_thinking, args=(stop,), daemon=True).start()

    try:
        full = ""
        with client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=conversation,
        ) as stream:
            for text in stream.text_stream:
                full += text
                emit("token", {"text": text})

        conversation.append({"role": "assistant", "content": full})
        emit("done", {"full": full})

        if glyph:
            threading.Thread(
                target=glyph.animate_response,
                args=("positive",),
                daemon=True,
            ).start()

    except anthropic.AuthenticationError:
        emit("error", {"message": "Invalid API key. Check config.env."})
    except anthropic.APIConnectionError:
        emit("error", {"message": "No connection to Anthropic API. Check WiFi."})
    except Exception as e:
        emit("error", {"message": str(e)})
    finally:
        stop.set()


@socketio.on("glyph_cmd")
def on_glyph_cmd(data):
    if not glyph:
        return
    cmd = data.get("cmd")
    if cmd == "pulse":
        threading.Thread(
            target=glyph.pulse_once,
            args=(data.get("led", "camera_ring"),),
            daemon=True,
        ).start()
    elif cmd == "off":
        glyph.all_off()
    elif cmd == "thinking":
        stop = threading.Event()
        threading.Thread(target=glyph.animate_thinking, args=(stop,), daemon=True).start()


@socketio.on("clear")
def on_clear():
    global conversation
    conversation = []
    emit("cleared")


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("SLEEPER starting on http://0.0.0.0:5000")
    print(f"  Claude API key: {'set' if os.environ.get('ANTHROPIC_API_KEY') else 'NOT SET'}")
    print(f"  Hardware: {_hw_status()}")
    socketio.run(app, host="0.0.0.0", port=5000, debug=False)
