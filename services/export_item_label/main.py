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
    item_name = str(data.get("item_name", "N/A"))
    label_code = str(data.get("label_code", "UNKNOWN"))

    # 1. Khởi tạo PDF và TẮT TỰ ĐỘNG NGẮT TRANG
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_auto_page_break(auto=False) # Quan trọng: Ngăn việc sinh thêm trang mới
    pdf.add_page()
    pdf.set_margins(2, 2, 2)

    # 2. Xử lý Font
    current_dir = os.path.dirname(os.path.abspath(__file__))
    font_path = os.path.join(current_dir, "Roboto-Regular.ttf")
    if os.path.exists(font_path):
        pdf.add_font("Roboto", "", font_path)
        current_font = "Roboto"
    else:
        current_font = "Arial"

    # 3. Vẽ Logo
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        logo_blob = bucket.blob("dewoo_logo.png")
        pdf.image(logo_blob.download_as_bytes(), x=2, y=5, w=18)
    except:
        pdf.rect(2, 5, 18, 18)

    # 4. Vẽ Tên sản phẩm (Tự động điều chỉnh Font chữ nếu tên quá dài)
    # Nếu tên dài hơn 50 ký tự, hạ font xuống 8 để tránh tràn
    font_size = 10 if len(item_name) < 50 else 8
    pdf.set_font(current_font, "", font_size)
    pdf.set_xy(23, 5)
    # Giới hạn chiều cao multi_cell để không đẩy nội dung xuống quá sâu
    pdf.multi_cell(52, 4.5, item_name, align="L")
    
    # 5. Vẽ Mã Label (Ép vị trí cố định sát mép dưới)
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 23) # Vị trí y cố định để không bị đẩy mất
    pdf.cell(52, 5, f"Mã: {label_code}", align="L")

    # 6. QR Code (Vị trí x=78 cố định bên phải)
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    qr_io = BytesIO()
    qr_img.save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=78, y=4, w=22)

    # 7. Xuất và Upload
    output_pdf = bytes(pdf.output())
    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(f"test_labels/{label_code}.pdf")
    blob.upload_from_string(output_pdf, content_type="application/pdf")
    
    return f"Success: 1 page PDF created for {label_code}"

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