from flask import Flask, request, jsonify
import os
from fpdf import FPDF
import qrcode
from io import BytesIO
from google.cloud import storage

app = Flask(__name__)

# Khởi tạo client storage ngoài hàm để tối ưu hiệu năng (reuse connection)
client = storage.Client()
BUCKET_NAME = "item_label"
font_path = os.path.join(os.getcwd(), "Roboto.ttf")

def generate_complex_label(data):
    # Lấy dữ liệu từ AppSheet
    item_name = data.get("item_name", "Tên sản phẩm")
    label_code = data.get("label_code", "QR-UNKNOWN")
    
    # --- BƯỚC 1: KHỞI TẠO ĐỐI TƯỢNG PDF TRƯỚC ---
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    pdf.set_margins(1, 1, 1)

    # --- BƯỚC 2: NẠP FONT SAU KHI ĐÃ CÓ ĐỐI TƯỢNG PDF ---
    if os.path.exists(font_path):
        # fpdf2 tự động xử lý unicode, không cần tham số uni=True như bản cũ
        pdf.add_font("VietnameseFont", "", font_path)
        pdf.add_font("VietnameseFont", "B", font_path) # Nạp thêm biến thể Bold nếu cần
        current_font = "VietnameseFont"
    else:
        current_font = "Arial"

    # 1. Xử lý Logo
    try:
        bucket = client.bucket(BUCKET_NAME)
        blob = bucket.blob("dewoo_logo.png")
        logo_bytes = BytesIO(blob.download_as_bytes())
        pdf.image(logo_bytes, x=2, y=2, w=18)
    except Exception as e:
        print(f"Lỗi tải logo: {e}")

    # 2. Tên sản phẩm (Sử dụng current_font đã nạp)
    pdf.set_font(current_font, "", 10) 
    pdf.set_xy(23, 2)
    # Lưu ý: multi_cell sẽ tự xuống dòng nếu tên sản phẩm dài
    pdf.multi_cell(52, 5, f"{item_name}", align="L")
    
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 22) # Đẩy vị trí Code xuống thấp hơn một chút để tránh đè tên SP
    pdf.cell(52, 5, f"Code: {label_code}", align="L")

    # 3. Tạo QR Code (Giữ nguyên logic BytesIO của bạn - rất tốt)
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    
    pdf.image(qr_buffer, x=78, y=2, w=18)

    # 4. Xuất PDF và Upload
    pdf_bytes = pdf.output() 
    target_blob = bucket.blob(f"labels/{label_code}.pdf")
    target_blob.upload_from_string(pdf_bytes, content_type="application/pdf")
    
    return target_blob.public_url
  
@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json()
    if not data:
        return jsonify({"error": "No data provided"}), 400
        
    try:
        url = generate_complex_label(data)
        return jsonify({"pdf_url": url}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))