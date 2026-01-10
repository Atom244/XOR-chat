from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room
from collections import defaultdict, deque
import time
import threading
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get("SECRET_KEY", "test_secret_key")
socketio = SocketIO(app)

ADMIN_PASSWORD = os.environ.get("ADMIN_PASS", "test_admin_pass")


# --- Функции шифрования ---
def generate_key():
    import random, string
    return ''.join(random.choices(string.ascii_letters + string.digits, k=16))

def xor_encrypt(text, key):
    encrypted = []
    for i, char in enumerate(text):
        encrypted.append(chr(ord(char) ^ ord(key[i % len(key)])))
    return "".join(encrypted).encode().hex()

# ===================== ХРАНИЛИЩЕ =====================
rooms = {}

# 1. ОБЩИЕ ЛИМИТЫ (ЧАТ)
MESSAGE_LIMIT = 20
MESSAGE_WINDOW = 3
JOIN_LIMIT = 1
    

# Хранилища
message_history = defaultdict(lambda: deque(maxlen=MESSAGE_LIMIT))
last_join = defaultdict(float)
ip_ban = {}

ROOM_TIMEOUT = 3600

# ===================== ФУНКЦИИ ЗАЩИТЫ =====================
def is_banned(ip):
    if ip in ip_ban and ip_ban[ip] > time.time():
        return True
    return False

def ban_ip(ip, seconds=60):
    ip_ban[ip] = time.time() + seconds
    print(f"[SECURITY] BAN IP {ip} на {seconds} сек")

def check_spam(ip):
    """Проверка частоты обычных сообщений"""
    now = time.time()
    history = message_history[ip]
    while history and history[0] < now - MESSAGE_WINDOW:
        history.popleft()
    history.append(now)
    if len(history) >= MESSAGE_LIMIT:
        return True
    return False

def check_join(ip):
    now = time.time()
    if now - last_join[ip] < JOIN_LIMIT:
        return True
    last_join[ip] = now
    return False


# ===================== ФОНОВЫЕ ЗАДАЧИ =====================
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

def daily_cleanup():
    while True:
        for room, data in rooms.items():
            data["messages"] = []
            data["last_active"] = time.time()
        time.sleep(86400)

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
        return render_template("admin_enter.html")
    return render_template("admin.html", rooms=rooms)

# ===================== SOCKET EVENTS =====================
@socketio.on('join')
def handle_join(data):
    ip = request.remote_addr
    if is_banned(ip):
        emit('message', "⚠ Вы заблокированы.")
        return
    if check_join(ip):
        ban_ip(ip, 30)
        emit('message', "⚠ Частый вход. Бан 30 сек.")
        return

    username = data['username']
    room = data['room']
    
    # Создание комнаты, если нет
    if room not in rooms:
        if len(rooms) > 200: return
        rooms[room] = {
            "key": generate_key(), 
            "messages": [], 
            "users": set(), 
            "last_active": time.time()
        }

    rooms[room]["users"].add(username)
    rooms[room]["last_active"] = time.time()
    join_room(room)

    # === [NEW] ПОДГРУЗКА ИСТОРИИ ===
    # Проверяем, есть ли сообщения в этой комнате
    if len(rooms[room]["messages"]) > 0:
        # Берем последние 50 сообщений (чтобы не перегрузить клиент)
        history = rooms[room]["messages"][-50:]
        
        # Отправляем маркер начала истории (опционально)
        # emit('message', "--- Последние сообщения ---")
        
        for msg_data in history:
            # Формируем строку как при обычной отправке: "User: Message"
            # Так как у нас в 'plain' лежит чистый текст, отправляем его.
            hist_msg = f"{msg_data['user']}: {msg_data['plain']}"
            
            # emit без параметра 'to' или 'broadcast' отправляет сообщение 
            # ТОЛЬКО тому пользователю, который вызвал событие (то есть вошедшему)
            emit('message', hist_msg)
            
        # emit('message', "--- Новые сообщения ---")
    # ===============================

    # Уведомление для всех остальных, что кто-то вошел
    emit('message', f"{username} присоединился к комнате {room}", to=room)

@socketio.on('leave')
def handle_leave(data):
    username = data['username']
    room = data['room']
    if room in rooms:
        rooms[room]["users"].discard(username)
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
        emit('message', "⚠ Слишком много сообщений! Бан 60 сек.")
        return

    room = data['room']
    msg = data['msg']
    username = data.get("username", "User")

    if room not in rooms: return

    # --- Обычное сообщение ---
    key = rooms[room]["key"]
    cipher = xor_encrypt(msg, key)
    
    # Сохраняем в историю
    rooms[room]["messages"].append({
        "time": time.strftime("%H:%M:%S"),
        "user": username,
        "plain": msg,
        "cipher": cipher
    })
    
    rooms[room]["last_active"] = time.time()
    emit('message', f"{username}: {msg}", to=room)

if __name__ == '__main__':
    print("[START] Server running...")
    socketio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True) # test run