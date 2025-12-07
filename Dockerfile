# Базовый образ
FROM python:3.10-slim

# Устанавливаем зависимости системы

# Создаем рабочую директорию
WORKDIR /app

# Копируем файлы проекта
COPY requirements.txt .
COPY server.py .
COPY encryption.py .
COPY templates ./templates

# Устанавливаем зависимости Python
RUN pip install --no-cache-dir -r requirements.txt

# Прокси для SocketIO
EXPOSE 5000

# Запуск Flask
CMD ["python", "server.py"]
