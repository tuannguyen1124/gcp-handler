import os
import qrcode
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage

# --- BƯỚC 1: KHỞI TẠO APP TRƯỚC ---
app = Flask(__name__)

# Khởi tạo Storage Client
storage_client = storage.Client()
BUCKET_NAME = "item_label"

# --- BƯỚC 2: CÁC HÀM LOGIC ---

def generate_complex_label(data):
    try:
        item_name = data.get("item_name", "SẢN PHẨM TEST")
        label_code = data.get("label_code", "TEST-123456")

        # Khởi tạo PDF
        pdf = FPDF(unit="mm", format=(100, 30))
        pdf.add_page()
        pdf.set_margins(1, 1, 1)

        # Xử lý Font Roboto
        font_path = os.path.join(os.getcwd(), "Roboto-Regular.ttf")
        if os.path.exists(font_path):
            pdf.add_font("RobotoFont", "", font_path)
            pdf.set_font("RobotoFont", "", 10)
            current_font = "RobotoFont"
        else:
            pdf.set_font("Arial", "", 10)
            current_font = "Arial"

        # Tải Logo từ Storage
        try:
            bucket = storage_client.bucket(BUCKET_NAME)
            logo_blob = bucket.blob("dewoo_logo.png")
            logo_bytes = BytesIO(logo_blob.download_as_bytes())
            pdf.image(logo_bytes, x=2, y=5, w=18)
        except Exception as e:
            print(f"Logo error: {e}")
            pdf.rect(2, 5, 18, 18)

        # Vẽ nội dung
        pdf.set_xy(23, 5)
        pdf.multi_cell(52, 5, item_name)
        
        pdf.set_font(current_font, "", 8)
        pdf.set_xy(23, 22)
        pdf.cell(52, 5, f"Ma: {label_code}")

        # Tạo QR Code
        qr = qrcode.QRCode(version=1, box_size=10, border=1)
        qr.add_data(label_code)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        
        qr_buffer = BytesIO()
        qr_img.save(qr_buffer, format='PNG')
        qr_buffer.seek(0)
        pdf.image(qr_buffer, x=78, y=5, w=20)

        # Xuất PDF ra bytes
        output_bytes = pdf.output()
        
        # Upload lên Storage
        target_blob = bucket.blob(f"test_labels/{label_code}.pdf")
        target_blob.upload_from_string(output_bytes, content_type="application/pdf")
        
        return str(target_blob.public_url)
    except Exception as e:
        print(f"Internal error: {str(e)}")
        raise e

# --- BƯỚC 3: CÁC ROUTE CỦA FLASK ---

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No JSON provided"}), 400
        
    try:
        pdf_url = generate_complex_label(data)
        return jsonify({
            "status": "success",
            "pdf_url": pdf_url
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    # Dùng cho chạy local
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))