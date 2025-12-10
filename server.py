from flask import Flask, render_template, request
from flask_socketio import SocketIO, join_room, leave_room, emit
import time
import threading
from encryption import generate_key, xor_encrypt, xor_decrypt
from collections import defaultdict, deque

app = Flask(__name__, template_folder="templates")
socketio = SocketIO(app, async_mode='eventlet')

ADMIN_PASSWORD = "QWBsina244"

# комнаты
rooms = {}

# спам-лимиты
MESSAGE_LIMIT = 5       # макс сообщений
MESSAGE_WINDOW = 3      # окно в секундах
JOIN_LIMIT = 1          # join не чаще 1 раза в секунду

# хранение активности
message_history = defaultdict(lambda: deque(maxlen=MESSAGE_LIMIT))
last_join = defaultdict(float)
ip_ban = {}  # ip → time_until_unban

ROOM_TIMEOUT = 3600  # 1 час


# ------------------ IP бан ------------------
def is_banned(ip):
    if ip in ip_ban and ip_ban[ip] > time.time():
        return True
    return False


def ban_ip(ip, seconds=60):
    ip_ban[ip] = time.time() + seconds
    print(f"[SECURITY] BAN IP {ip} на {seconds} сек")


# ------------------ Анти-спам ------------------
def check_spam(ip):
    now = time.time()

    # история сообщений
    history = message_history[ip]

    # удаляем старые записи
    while history and history[0] < now - MESSAGE_WINDOW:
        history.popleft()

    # добавляем текущее сообщение
    history.append(now)

    if len(history) >= MESSAGE_LIMIT:
        return True

    return False


# ------------------ Анти-спам JOIN ------------------
def check_join(ip):
    now = time.time()
    if now - last_join[ip] < JOIN_LIMIT:
        return True
    last_join[ip] = now
    return False


# ------------------ очистка пустых комнат ------------------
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
        time.sleep(60)


# ------------------ ежедневная очистка истории ------------------
def daily_cleanup():
    while True:
        print("[INFO] Ежедневная очистка истории сообщений...")
        for room, data in rooms.items():
            data["messages"] = []
            data["last_active"] = time.time()
        time.sleep(86400)  # 24 часа


# запускаем фоновые процессы
threading.Thread(target=cleanup_rooms, daemon=True).start()
threading.Thread(target=daily_cleanup, daemon=True).start()


# ===================== ROUTES =====================
@app.route('/')
def index():
    return render_template("index.html")


@app.route('/admin')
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


# ===================== SOCKET EVENTS =====================
@socketio.on('join')
def handle_join(data):
    ip = request.remote_addr

    if is_banned(ip):
        emit('message', "⚠ Вы временно заблокированы.")
        return

    if check_join(ip):
        ban_ip(ip, 30)
        emit('message', "⚠ Подозрительная активность (слишком частый вход).")
        return

    username = data['username']
    room = data['room']

    # ограничение на кол-во новых комнат
    if room not in rooms and len(rooms) > 200:
        emit('message', "⚠ Превышено число комнат. Попробуйте позже.")
        return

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
    ip = request.remote_addr

    if is_banned(ip):
        emit('message', "⚠ Вы временно заблокированы.")
        return

    if check_spam(ip):
        ban_ip(ip, 60)
        emit('message', "⚠ Слишком много сообщений! IP временно заблокирован.")
        return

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


# ===================== START =====================
if __name__ == '__main__':
    print("[START] Chat server running on :5000")
    socketio.run(app, host="0.0.0.0", port=5000)
