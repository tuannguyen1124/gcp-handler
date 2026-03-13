from flask import Flask, request, jsonify
import os
import qrcode
import psycopg2
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage

app = Flask(__name__)

# Cấu hình từ môi trường (Cloud Build đã set)
BUCKET_NAME = "item_label"
INSTANCE_CONNECTION_NAME = os.environ.get('INSTANCE_CONNECTION_NAME')
DB_USER = os.environ.get('DB_USER')
DB_PASS = os.environ.get('DB_PASS')
DB_NAME = os.environ.get('DB_NAME')

# Khởi tạo Storage Client
storage_client = storage.Client()

def update_db_pdf_link(label_code, pdf_url):
    """Cập nhật link PDF trực tiếp vào Cloud SQL"""
    conn = None
    try:
        # Kết nối qua Unix Socket (đặc thù Cloud Run -> Cloud SQL)
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASS,
            host=f'/cloudsql/{INSTANCE_CONNECTION_NAME}'
        )
        cur = conn.cursor()
        query = "UPDATE item_label SET pdf_link = %s WHERE label_code = %s"
        cur.execute(query, (pdf_url, label_code))
        conn.commit()
        cur.close()
        print(f"✅ Đã cập nhật DB cho mã: {label_code}")
    except Exception as e:
        print(f"❌ Lỗi cập nhật DB: {e}")
    finally:
        if conn:
            conn.close()

def generate_complex_label(data):
    item_name = data.get("item_name", "N/A")
    label_code = data.get("label_code", "UNKNOWN")

    # 1. Khởi tạo PDF (Kích thước 100x30mm)
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    pdf.set_margins(1, 1, 1)

    # 2. Nạp Font Unicode (Bắt buộc phải có file Roboto-Regular.ttf trong thư mục)
    font_path = os.path.join(os.getcwd(), "Roboto.ttf")
    if os.path.exists(font_path):
        pdf.add_font("Roboto", "", font_path)
        pdf.add_font("Roboto", "B", font_path)
        current_font = "Roboto"
    else:
        current_font = "Arial" # Sẽ bị lỗi dấu nếu không có Roboto-Regular.ttf

    # 3. Chèn Logo từ Cloud Storage
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        logo_blob = bucket.blob("dewoo_logo.png")
        logo_bytes = BytesIO(logo_blob.download_as_bytes())
        pdf.image(logo_bytes, x=2, y=5, w=18)
    except Exception as e:
        print(f"⚠️ Không tải được logo: {e}")

    # 4. Vẽ Tên sản phẩm (Phần giữa)
    pdf.set_font(current_font, "B", 10)
    pdf.set_xy(23, 5)
    # multi_cell tự động xuống dòng cho tên dài
    pdf.multi_cell(52, 5, item_name, align="L")
    
    # Mã Label nhỏ bên dưới tên
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 20)
    pdf.cell(52, 5, f"Mã: {label_code}", align="L")

    # 5. Tạo và chèn Mã QR (Phần bên phải)
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=78, y=5, w=20)

    # 6. Xuất PDF ra Bytes và Upload lên Storage
    pdf_bytes = pdf.output() # fpdf2 trả về bytes/bytearray
    target_blob = bucket.blob(f"labels/{label_code}.pdf")
    target_blob.upload_from_string(pdf_bytes, content_type="application/pdf")
    
    # Lấy URL công khai
    pdf_url = target_blob.public_url
    
    # 7. Cập nhật vào Database
    update_db_pdf_link(label_code, pdf_url)
    
    return pdf_url

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Dữ liệu không hợp lệ"}), 400
        
    try:
        url = generate_complex_label(data)
        return jsonify({
            "status": "success",
            "pdf_url": url
        }), 200
    except Exception as e:
        print(f"🔥 Lỗi hệ thống: {str(e)}")
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    # Cloud Run sử dụng biến PORT
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)