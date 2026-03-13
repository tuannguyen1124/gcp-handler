from flask import Flask, request, jsonify
import os
import qrcode
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage

app = Flask(__name__)

# Cấu hình Storage
BUCKET_NAME = "item_label"
storage_client = storage.Client()

def generate_complex_label(data):
    item_name = data.get("item_name", "SẢN PHẨM TEST")
    label_code = data.get("label_code", "TEST-123456")

    # 1. Khởi tạo PDF (Kích thước 100x30mm)
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    pdf.set_margins(1, 1, 1)

    # 2. Nạp Font Unicode (Đảm bảo có file Roboto-Regular.ttf cùng cấp main.py)
    # Tên font đặt là 'Roboto' để dùng cho cả Regular và Bold
    font_path = os.path.join(os.getcwd(), "Roboto-Regular.ttf")
    if os.path.exists(font_path):
        pdf.add_font("Roboto", "", font_path)
        pdf.add_font("Roboto", "B", font_path)
        current_font = "Roboto"
    else:
        current_font = "Arial" 

    # 3. Chèn Logo từ Cloud Storage
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        logo_blob = bucket.blob("dewoo_logo.png")
        logo_bytes = BytesIO(logo_blob.download_as_bytes())
        pdf.image(logo_bytes, x=2, y=5, w=18)
    except Exception as e:
        print(f"⚠️ Không tải được logo: {e}")
        # Nếu không có logo, vẽ một hình chữ nhật thay thế để test bố cục
        pdf.rect(2, 5, 18, 18)

    # 4. Vẽ Tên sản phẩm (Phần giữa)
    pdf.set_font(current_font, "B", 10)
    pdf.set_xy(23, 5)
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
    pdf_bytes = pdf.output() 
    target_blob = bucket.blob(f"test_labels/{label_code}.pdf") # Lưu vào folder test_labels
    target_blob.upload_from_string(pdf_bytes, content_type="application/pdf")
    
    return target_blob.public_url

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json()
    if not data:
        return jsonify({"error": "No data"}), 400
        
    try:
        url = generate_complex_label(data)
        return jsonify({
            "status": "success",
            "pdf_url": url
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)