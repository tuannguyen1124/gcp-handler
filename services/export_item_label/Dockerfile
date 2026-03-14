FROM python:3.10-slim

RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chép toàn bộ file trong thư mục hiện tại vào container
COPY . .

# Cloud Run yêu cầu ứng dụng lắng nghe trên port này
ENV PORT 8080

CMD ["python", "main.py"]