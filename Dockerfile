FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TF_CPP_MIN_LOG_LEVEL=2 \
    TF_ENABLE_ONEDNN_OPTS=0 \
    PORT=3000

WORKDIR /app

# Instal dependensi terlebih dahulu agar layer dapat di-cache
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "from tensorflow.keras.applications import MobileNetV2; MobileNetV2(weights='imagenet')"

# Salin source code aplikasi dan model CNN
COPY . .
RUN mkdir -p data app/static/uploads ml/models backups

EXPOSE 3000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-3000}"]
