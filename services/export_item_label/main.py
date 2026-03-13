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
    # Lấy dữ liệu từ AppSheet gửi sang, nếu không có thì dùng mặc định
    item_name = data.get("item_name", "Tên sản phẩm")
    label_code = data.get("label_code", "QR-UNKNOWN")
    
    if os.path.exists(font_path):
        pdf.add_font("VietnameseFont", "", font_path, uni=True)
        current_font = "VietnameseFont"
    else:
        # Nếu không tìm thấy font, quay lại Arial mặc định (sẽ bị lỗi dấu)
        current_font = "Arial"

    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    pdf.set_margins(1, 1, 1)

    # 1. Xử lý Logo
    try:
        bucket = client.bucket(BUCKET_NAME)
        blob = bucket.blob("dewoo_logo.png")
        logo_bytes = BytesIO(blob.download_as_bytes())
        pdf.image(logo_bytes, x=2, y=2, w=18)
    except Exception as e:
        print(f"Lỗi tải logo: {e}")

    # 2. Tên sản phẩm
    pdf.set_font(current_font, "B", 10)
    pdf.set_xy(23, 2) # X = logo_width(18) + lề(2) + khoảng cách(3)
    pdf.multi_cell(52, 5, f" {item_name}", align="L")
    
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 15)
    pdf.cell(52, 5, f" Code: {label_code}", align="L")

    # 3. Tạo QR Code trong bộ nhớ (không dùng file tạm để tránh lỗi permission trên Cloud Run)
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    
    pdf.image(qr_buffer, x=78, y=2, w=18)

    # 4. Xuất PDF ra Bytes
    # Lưu ý: fpdf2 dùng .output() trả về bytes nếu không có tham số file
    pdf_bytes = pdf.output() 

    # 5. Upload lên GCS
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