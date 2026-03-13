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

    # 2. Nạp Font Unicode (Bắt buộc phải có file Roboto-Regular.ttf cùng cấp main.py)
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
        print(f"⚠️ Logo error: {e}")
        pdf.rect(2, 5, 18, 18) # Vẽ khung thay thế nếu thiếu logo

    # 4. Vẽ Tên sản phẩm
    pdf.set_font(current_font, "B", 10)
    pdf.set_xy(23, 5)
    pdf.multi_cell(52, 5, item_name, align="L")
    
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 22)
    pdf.cell(52, 5, f"Mã: {label_code}", align="L")

    # 5. Tạo Mã QR bằng BytesIO (Không tạo file tạm)
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=78, y=5, w=20)

    # 6. XUẤT PDF RA BYTES
    pdf_bytes = pdf.output() 

    # 7. UPLOAD LÊN STORAGE VÀ LẤY URL
    # Lưu vào folder labels_test để dễ quản lý
    target_blob = bucket.blob(f"labels_test/{label_code}.pdf")
    target_blob.upload_from_string(pdf_bytes, content_type="application/pdf")
    
    # Trả về URL (Cần đảm bảo Bucket đã được phân quyền công khai hoặc AppSheet có quyền đọc)
    return target_blob.public_url

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json()
    if not data:
        return jsonify({"error": "No data"}), 400
        
    try:
        # Lấy URL sau khi đã upload thành công
        pdf_url = generate_complex_label(data)
        
        # TRẢ VỀ JSON CHỨA URL (Đây là bước sửa lỗi bytearray)
        return jsonify({
            "status": "success",
            "pdf_url": pdf_url
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)