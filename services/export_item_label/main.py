import os
import qrcode
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage

app = Flask(__name__)

# Khởi tạo Cloud Storage Client
storage_client = storage.Client()
BUCKET_NAME = "item_label"

def generate_and_upload(data):
    try:
        item_name = data.get("item_name", "SẢN PHẨM TEST")
        label_code = data.get("label_code", "TEST-123456")

        # 1. Khởi tạo PDF (100x30mm)
        pdf = FPDF(unit="mm", format=(100, 30))
        pdf.add_page()
        pdf.set_margins(1, 1, 1)

        # 2. Xử lý Font Roboto (Lấy đường dẫn tuyệt đối cùng cấp với file hiện tại)
        current_dir = os.path.dirname(os.path.abspath(__file__))
        font_path = os.path.join(current_dir, "Roboto-Regular.ttf")
        
        if os.path.exists(font_path):
            pdf.add_font("Roboto", "", font_path)
            pdf.set_font("Roboto", "", 10)
        else:
            # Nếu không tìm thấy font, log lỗi và dùng font mặc định để không crash
            print(f"❌ Error: Font not found at {font_path}")
            pdf.set_font("Arial", "", 10)

        # 3. Vẽ Logo từ Storage
        try:
            bucket = storage_client.bucket(BUCKET_NAME)
            logo_blob = bucket.blob("dewoo_logo.png")
            pdf.image(BytesIO(logo_blob.download_as_bytes()), x=2, y=5, w=18)
        except Exception as e:
            print(f"⚠️ Logo error: {e}")
            pdf.rect(2, 5, 18, 18) # Vẽ khung thay thế

        # 4. Vẽ Nội dung văn bản
        pdf.set_xy(23, 5)
        pdf.multi_cell(52, 5, item_name, align="L")
        
        pdf.set_font_size(8)
        pdf.set_xy(23, 22)
        pdf.cell(52, 5, f"Mã: {label_code}", align="L")

        # 5. Tạo Mã QR
        qr = qrcode.QRCode(version=1, box_size=10, border=1)
        qr.add_data(label_code)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        
        qr_buffer = BytesIO()
        qr_img.save(qr_buffer, format='PNG')
        qr_buffer.seek(0)
        pdf.image(qr_buffer, x=78, y=5, w=20)

        # 6. Xuất PDF ra Bytes và Upload (Đây là bước then chốt)
        pdf_output = pdf.output() # Lấy dữ liệu PDF
        
        blob_name = f"test_labels/{label_code}.pdf"
        target_blob = bucket.blob(blob_name)
        target_blob.upload_from_string(pdf_output, content_type="application/pdf")
        
        print(f"✅ Success: File uploaded to {blob_name}")
        return True

    except Exception as e:
        print(f"❌ Critical Error in generate_and_upload: {str(e)}")
        raise e

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True)
    if not data:
        return "Error: No JSON data received", 400
        
    try:
        # Thực hiện logic
        generate_and_upload(data)
        
        # TRẢ VỀ TEXT ĐƠN GIẢN (Không trả về Link, không trả về PDF)
        return "SUCCESS: File exported to Cloud Storage", 200
        
    except Exception as e:
        # Chỉ trả về text của lỗi để tránh lỗi convert JSON
        return f"System Error: {str(e)}", 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)