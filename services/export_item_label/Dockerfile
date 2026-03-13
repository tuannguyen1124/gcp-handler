# 1. Sử dụng Python bản nhẹ (slim) để giảm dung lượng image
FROM python:3.10-slim

# 2. Thiết lập thư mục làm việc trong container
WORKDIR /app

# 3. Sao chép file requirements vào trước để tận dụng cache của Docker
COPY requirements.txt .

# 4. Cài đặt các thư viện
RUN pip install --no-cache-dir -r requirements.txt

# 5. Sao chép toàn bộ mã nguồn vào container
COPY . .

# 6. Cloud Run sẽ cung cấp cổng qua biến môi trường $PORT (thường là 8080)
ENV PORT 8080

# 7. Lệnh chạy ứng dụng sử dụng Gunicorn
# main:app có nghĩa là file main.py và đối tượng Flask là app
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 main:app