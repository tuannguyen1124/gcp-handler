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
    # Chuẩn hóa dữ liệu đầu vào
    item_name = str(data.get("item_name", "N/A"))
    label_code = str(data.get("label_code", "UNKNOWN"))
    lot_number = str(data.get("lot_number", "N/A"))

    # 1. Khởi tạo PDF và Cấu hình chung
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    # 2. Quản lý Fonts
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    fonts = {
        "Roboto": os.path.join(curr_dir, "Roboto-Regular.ttf"),
        "RobotoB": os.path.join(curr_dir, "Roboto-Bold.ttf"),
        "Logo": os.path.join(curr_dir, "Conthrax-SemiBold.otf")
    }
    
    # Kiểm tra và nạp font
    if all(os.path.exists(path) for path in fonts.values()):
        pdf.add_font("Roboto", "", fonts["Roboto"])
        pdf.add_font("Roboto", "B", fonts["RobotoB"])
        pdf.add_font("LogoFont", "", fonts["Logo"])
        font_main = "Roboto"
        font_logo = "LogoFont"
    else:
        font_main = "Arial"
        font_logo = "Arial"

    # 3. Vẽ Khung viền và Đường kẻ (Cấu trúc cơ bản)
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        # Border ngoài
    pdf.line(70, 1, 70, 29)       # Vách ngăn cột QR
    pdf.line(1, 15, 70, 15)       # Ngang 1: Dưới Name
    pdf.line(1, 22, 70, 22)       # Ngang 2: Dưới Mã SP
    pdf.line(35, 15, 35, 22)      # Dọc: Chia Mã SP và Lô

    # --- HÀNG 1: LOGO (TEXT) & NAME ---
    # Logo bằng Font
    pdf.set_font(font_logo, "", 10) # Tăng size lên 10 để nổi bật
    pdf.set_xy(2, 4)
    pdf.cell(15, 7, "DEWOO", align="L")

    # Name: Bold
    pdf.set_font(font_main, "B", 8.5)
    pdf.set_xy(18, 2)
    pdf.multi_cell(50, 4, item_name, align="L")

    # --- HÀNG 2: MÃ SP & SỐ LÔ ---
    pdf.set_font(font_main, "", 7)
    
    # Mã SP
    pdf.set_xy(2, 15)
    pdf.cell(10, 7, "Mã SP:", align="L")
    pdf.set_font(font_main, "B", 7) # Đậm phần value
    pdf.cell(22, 7, label_code, align="R")
    
    # Số lô
    pdf.set_font(font_main, "", 7)
    pdf.set_xy(36, 15)
    pdf.cell(10, 7, "Số lô:", align="L")
    pdf.set_font(font_main, "B", 7)
    pdf.cell(23, 7, lot_number, align="R")

    # --- HÀNG 3: TRỐNG (Dự phòng) ---
    # Bạn có thể thêm nội dung vào y=22 tại đây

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