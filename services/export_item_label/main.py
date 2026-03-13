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

    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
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
    h_row1 = 14
    y_base = 1

    # Vẽ Khung và Lưới
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        
    pdf.line(70, 1, 70, 29)       
    pdf.line(1, 15, 70, 15)       
    pdf.line(1, 22, 70, 22)       
    pdf.line(35, 15, 35, 22)      

    # 1. TÍNH TOÁN ĐỘ RỘNG LOGO ĐỂ TRÁNH ĐÈ
    pdf.set_font(font_logo, "", 10)
    logo_text = "DEWOO"
    logo_width = pdf.get_string_width(logo_text) + 2 # Cộng thêm 2mm lề phải của logo
    
    # Vẽ Logo căn giữa dọc
    pdf.set_xy(2, y_base + 4) 
    pdf.cell(logo_width, 6, logo_text, align="L")

    # 2. VẼ NAME BÊN CẠNH LOGO (DÙNG TỌA ĐỘ X ĐỘNG)
    pdf.set_font(font_main, "B", 8.5)
    
    # Tọa độ x của name bắt đầu sau logo
    x_name = 2 + logo_width + 1 # x gốc + độ rộng logo + 1mm khoảng cách
    # Chiều rộng còn lại cho name (đến vách ngăn x=70)
    w_name = 70 - x_name - 1 

    line_height = 4
    # Ước tính chiều cao để căn giữa dọc
    str_w = pdf.get_string_width(item_name)
    num_lines = (str_w // w_name) + 1
    total_text_height = num_lines * line_height
    y_name_centered = y_base + (h_row1 - total_text_height) / 2
    
    pdf.set_xy(x_name, max(y_name_centered, 2))
    pdf.multi_cell(w_name, line_height, item_name, align="L")

    # --- CÁC PHẦN CÒN LẠI GIỮ NGUYÊN ---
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

    qr_data = qrcode.make(label_code)
    qr_io = BytesIO()
    qr_data.save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=71, y=1.5, w=27)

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