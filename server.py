from flask import Flask, render_template, request
from flask_socketio import SocketIO, join_room, leave_room, emit
import time
import threading
from encryption import generate_key, xor_encrypt, xor_decrypt

app = Flask(__name__, template_folder="templates")
socketio = SocketIO(app, async_mode='threading')

ADMIN_PASSWORD = "admin123"

# комнаты: ключ, логи сообщений и пользователи
rooms = {}

# таймаут для пустых комнат (в секундах)
ROOM_TIMEOUT = 3600  # 1 час

# ------------------ фоновый поток для очистки комнат ------------------
def cleanup_rooms():
    while True:
        now = time.time()
        empty_rooms = []
        for room, data in list(rooms.items()):
            if len(data["users"]) == 0 and now - data["last_active"] > ROOM_TIMEOUT:
                empty_rooms.append(room)
        for room in empty_rooms:
            del rooms[room]
            print(f"[INFO] Комната {room} удалена из-за таймаута")
        time.sleep(60)  # проверяем каждые 60 секунд

threading.Thread(target=cleanup_rooms, daemon=True).start()
# ---------------------------------------------------------------------

@app.route('/')
def index():
    return render_template("index.html")

@app.route('/admin', methods=['GET'])
def admin():
    password = request.args.get("pass", "")
    if password != ADMIN_PASSWORD:
        return """
        <h3>Введите пароль администратора:</h3>
        <form method="get">
            <input type="password" name="pass">
            <input type="submit" value="Войти">
        </form>
        """
    return render_template("admin.html", rooms=rooms)

@socketio.on('join')
def handle_join(data):
    username = data['username']
    room = data['room']

    if room not in rooms:
        rooms[room] = {
            "key": generate_key(),
            "messages": [],
            "users": set(),
            "last_active": time.time()
        }

    rooms[room]["users"].add(username)
    rooms[room]["last_active"] = time.time()

    join_room(room)
    emit('message', f"{username} присоединился к комнате {room}", to=room)

@socketio.on('leave')
def handle_leave(data):
    username = data['username']
    room = data['room']
    if room in rooms:
        rooms[room]["users"].discard(username)
        rooms[room]["last_active"] = time.time()
    leave_room(room)
    emit('message', f"{username} покинул комнату {room}", to=room)

@socketio.on('message')
def handle_message(data):
    room = data['room']
    msg = data['msg']
    username = data.get("username", "User")

    if room not in rooms:
        return

    key = rooms[room]["key"]
    cipher = xor_encrypt(msg, key)
    rooms[room]["messages"].append({
        "time": time.strftime("%H:%M:%S"),
        "user": username,
        "plain": msg,
        "cipher": cipher
    })
    rooms[room]["last_active"] = time.time()

    emit('message', f"{username}: {msg}", to=room)

if __name__ == '__main__':
    socketio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
