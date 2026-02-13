# Sử dụng phiên bản slim để nhẹ image
FROM python:3.10-slim

# Thiết lập biến môi trường để Python không tạo file .pyc và log được in ra ngay lập tức
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

# Cài đặt các thư viện hệ thống cần thiết cho driver pg8000 hoặc psycopg2 nếu cần
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Thiết lập thư mục làm việc
WORKDIR /app

# Copy và cài đặt requirements trước để tận dụng Docker Cache (giúp build nhanh hơn ở các lần sau)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy toàn bộ code vào container
COPY . .

# Chạy gunicorn. 
# --timeout 0 giúp Cloud Run tự quản lý việc ngắt kết nối thay vì gunicorn tự ngắt khi xử lý lâu.
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 main:app
