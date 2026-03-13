import os
import qrcode
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage

app = Flask(__name__)
storage_client = storage.Client()
BUCKET_NAME = "item_label"

def generate_complex_label(data):
    # Đảm bảo dữ liệu là String để tránh TypeError
    item_name = str(data.get("item_name", "N/A"))
    label_code = str(data.get("label_code", "UNKNOWN"))

    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    
    # 1. Xử lý Font
    current_dir = os.path.dirname(os.path.abspath(__file__))
    font_path = os.path.join(current_dir, "Roboto-Regular.ttf")
    if os.path.exists(font_path):
        pdf.add_font("Roboto", "", font_path)
        pdf.set_font("Roboto", "", 10)
        current_font = "Roboto"
    else:
        pdf.set_font("Arial", "", 10)
        current_font = "Arial"

    # 2. Xử lý Logo (Cách an toàn nhất cho fpdf2)
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        logo_blob = bucket.blob("dewoo_logo.png")
        # Tải về dạng bytes thay vì BytesIO để tránh TypeError trên một số bản fpdf
        logo_data = logo_blob.download_as_bytes()
        pdf.image(logo_data, x=2, y=5, w=18)
    except Exception as e:
        print(f"Logo error log: {str(e)}")
        pdf.rect(2, 5, 18, 18)

    # 3. Vẽ text
    pdf.set_xy(23, 5)
    pdf.multi_cell(52, 5, item_name)
    
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 22)
    pdf.cell(52, 5, f"Ma: {label_code}")

    # 4. QR Code
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    # Chuyển QR sang bytes
    qr_io = BytesIO()
    qr_img.save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=78, y=5, w=20) # Sử dụng .getvalue() để lấy bytes

    # 5. Xuất và Upload
    output_pdf = pdf.output()
    # fpdf2 có thể trả về bytearray, ta ép về bytes thuần túy cho chắc chắn
    if isinstance(output_pdf, bytearray):
        output_pdf = bytes(output_pdf)
    
    blob_path = f"test_labels/{label_code}.pdf"
    target_blob = storage_client.bucket(BUCKET_NAME).blob(blob_path)
    target_blob.upload_from_string(output_pdf, content_type="application/pdf")
    
    return f"Uploaded: {blob_path}"

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True)
    if not data:
        return "Loi: JSON rỗng", 400
        
    try:
        msg = generate_complex_label(data)
        return str(msg), 200
    except Exception as e:
        # In lỗi chi tiết ra Log của Cloud Run để bạn xem được dòng nào bị lỗi
        import traceback
        print(traceback.format_exc())
        return f"Loi he thong: {type(e).__name__} - {str(e)[:100]}", 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))