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
    lot_number = str(data.get("lot_number", "N/A"))

    # 1. Khởi tạo PDF (100x30mm)
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    # 2. Quản lý Fonts
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    font_main = "Arial"
    font_logo = "Arial"
    
    if os.path.exists(os.path.join(curr_dir, "Roboto-Regular.ttf")):
        pdf.add_font("Roboto", "", os.path.join(curr_dir, "Roboto-Regular.ttf"))
        pdf.add_font("Roboto", "B", os.path.join(curr_dir, "Roboto-Bold.ttf"))
        pdf.add_font("LogoFont", "", os.path.join(curr_dir, "Conthrax-SemiBold.otf"))
        font_main = "Roboto"
        font_logo = "LogoFont"

    # --- THIẾT LẬP THÔNG SỐ HÀNG 1 ---
    h_row1 = 14  # Chiều cao hàng 1 (từ y=1 đến y=15)
    y_base = 1   # Điểm bắt đầu y của hàng 1

    # 3. Vẽ Khung và Lưới
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        # Border ngoài
    pdf.line(70, 1, 70, 29)       # Vách ngăn dọc QR
    pdf.line(1, 15, 70, 15)       # Ngang chia Hàng 1 và 2
    pdf.line(1, 22, 70, 22)       # Ngang chia Hàng 2 và 3
    pdf.line(35, 15, 35, 22)      # Dọc chia Mã SP và Lô

    # --- CĂN GIỮ LOGO THEO CHIỀU DỌC ---
    # Logo cao khoảng 6mm, để căn giữa ô 14mm: y = y_base + (14 - 6)/2 = 5
    pdf.set_font(font_logo, "", 10)
    pdf.set_xy(2, y_base + 4) 
    pdf.cell(15, 6, "DEWOO", align="L")

    # --- CĂN GIỮ NAME THEO CHIỀU DỌC ---
    pdf.set_font(font_main, "B", 8.5)
    line_height = 4
    # Tính toán độ dài text để biết bao nhiêu dòng (chiều rộng ô là 50mm)
    # multi_cell không trả về số dòng trực tiếp, nên ta dùng phương pháp tính tương đối
    # Hoặc đơn giản là dùng cơ chế của FPDF2 để tính chiều cao của chuỗi
    text_height = pdf.get_string_width(item_name) # Đây là chiều dài 1 dòng
    
    # Ước tính số dòng (Rộng 50mm)
    num_lines = (pdf.get_string_width(item_name) // 48) + 1
    total_text_height = num_lines * line_height
    
    # Tính y để căn giữa: y = y_base + (h_row1 - total_text_height) / 2
    y_name_centered = y_base + (h_row1 - total_text_height) / 2
    # Đảm bảo y không quá thấp
    y_name_centered = max(y_name_centered, 2) 

    pdf.set_xy(18, y_name_centered)
    pdf.multi_cell(50, line_height, item_name, align="L")

    # --- HÀNG 2: MÃ SP & SỐ LÔ (Căn giữa dọc ô 7mm) ---
    pdf.set_font(font_main, "", 7)
    y_h2 = 15
    h_h2 = 7
    
    pdf.set_xy(2, y_h2)
    pdf.cell(10, h_h2, "Mã SP:", align="L")
    pdf.set_font(font_main, "B", 7)
    pdf.cell(22, h_h2, label_code, align="R")
    
    pdf.set_font(font_main, "", 7)
    pdf.set_xy(36, y_h2)
    pdf.cell(10, h_h2, "Số lô:", align="L")
    pdf.set_font(font_main, "B", 7)
    pdf.cell(23, h_h2, lot_number, align="R")

    # --- CỘT QR CODE ---
    qr_data = qrcode.make(label_code)
    qr_io = BytesIO()
    qr_data.save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=71, y=1.5, w=27)

    # 4. Xuất và Upload
    blob_path = f"test_labels/{label_code}.pdf"
    storage_client.bucket(BUCKET_NAME).blob(blob_path).upload_from_string(
        bytes(pdf.output()), content_type="application/pdf"
    )
    return blob_path

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True) or {}
    try:
        path = generate_complex_label(data)
        return jsonify({"status": "success", "path": path}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))