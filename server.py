from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room
from collections import defaultdict, deque
import time
import threading
import encryption
import os

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "secret_app")
socketio = SocketIO(app)

ADMIN_PASSWORD = os.environ.get("ADMIN_PASS", "secret_admin")

#  STORAGE 
rooms = {}
user_keys = {}  # sid -> xor key

MESSAGE_LIMIT = 20
MESSAGE_WINDOW = 3
JOIN_LIMIT = 1
ROOM_TIMEOUT = 3600

message_history = defaultdict(lambda: deque(maxlen=MESSAGE_LIMIT))
last_join = defaultdict(float)
ip_ban = {}

#  SPAM PROTECTION 
def is_banned(ip):
    return ip in ip_ban and ip_ban[ip] > time.time()

def ban_ip(ip, seconds=60):
    ip_ban[ip] = time.time() + seconds

def check_spam(ip):
    now = time.time()
    history = message_history[ip]
    while history and history[0] < now - MESSAGE_WINDOW:
        history.popleft()
    history.append(now)
    return len(history) >= MESSAGE_LIMIT

def check_join(ip):
    now = time.time()
    if now - last_join[ip] < JOIN_LIMIT:
        return True
    last_join[ip] = now
    return False

#  BACKGROUND 
def cleanup_rooms():
    while True:
        now = time.time()
        for room in list(rooms.keys()):
            if not rooms[room]["sids"] and now - rooms[room]["last_active"] > ROOM_TIMEOUT:
                del rooms[room]
        time.sleep(60)

threading.Thread(target=cleanup_rooms, daemon=True).start()

#  ROUTES 
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/admin")
def admin():
    if request.args.get("pass", "") != ADMIN_PASSWORD:
        return render_template("admin_enter.html")
    return render_template("admin.html", rooms=rooms)

@app.route("/get-rsa-key")
def get_rsa_key():
    return jsonify({"e": encryption.E, "n": encryption.N})

#  SOCKET EVENTS 
@socketio.on("handshake_key")
def handle_handshake(data):
    encrypted_key = data.get("rsa_encrypted_key")
    xor_key = encryption.rsa_decrypt_key(encrypted_key)
    user_keys[request.sid] = xor_key
    emit("handshake_ok", {"status": "ok"})


@socketio.on("join")
def handle_join(data):
    ip = request.remote_addr
    if is_banned(ip) or check_join(ip):
        return

    username = data["username"]
    room = data["room"]
    sid = request.sid

    if room not in rooms:
        rooms[room] = {
            "messages": [],
            "sids": set(),
            "last_active": time.time()
        }

    rooms[room]["sids"].add(sid)
    rooms[room]["last_active"] = time.time()
    join_room(room)

    # Отправка истории новому пользователю (шифруем его ключом)
    client_key = user_keys.get(sid)
    if client_key:
        for msg in rooms[room]["messages"][-50:]:
            text = f"{msg['user']}: {msg['plain']}"
            cipher = encryption.xor_encrypt(text, client_key)
            emit("message", {"cipher": cipher}, to=sid)

    broadcast_encrypted_message(f"System: {username} joined the room", room)


@socketio.on("leave")
def handle_leave(data):
    username = data["username"]
    room = data["room"]
    sid = request.sid

    if room in rooms:
        rooms[room]["sids"].discard(sid)

    leave_room(room)

    if sid in user_keys:
        del user_keys[sid]

    broadcast_encrypted_message(f"System: {username} left the room", room)


@socketio.on("message")
def handle_message(data):
    ip = request.remote_addr
    if is_banned(ip):
        return

    if check_spam(ip):
        ban_ip(ip, 60)
        return

    room = data["room"]
    username = data.get("username", "User")
    cipher = data.get("cipher")

    if room not in rooms:
        return

    sender_key = user_keys.get(request.sid)
    if not sender_key:
        return

    plain_text = encryption.xor_decrypt(cipher, sender_key)

    rooms[room]["messages"].append({
        "time": time.strftime("%H:%M:%S"),
        "user": username,
        "plain": plain_text
    })
    rooms[room]["last_active"] = time.time()

    broadcast_encrypted_message(f"{username}: {plain_text}", room)


def broadcast_encrypted_message(text, room):
    if room not in rooms:
        return

    for sid in list(rooms[room]["sids"]):
        client_key = user_keys.get(sid)
        if client_key:
            cipher = encryption.xor_encrypt(text, client_key)
            socketio.emit("message", {"cipher": cipher}, to=sid)


#  START 
if __name__ == "__main__":
    print("[START] Encrypted server running")
    socketio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
