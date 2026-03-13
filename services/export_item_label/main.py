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
    try:
        item_name = str(data.get("item_name", "N/A"))
        label_code = str(data.get("label_code", "UNKNOWN"))
        lot_number = str(data.get("lot_number", "N/A"))

        # 1. Khởi tạo PDF (100x30mm), Margin = 1mm
        pdf = FPDF(unit="mm", format=(100, 30))
        pdf.set_margins(1, 1, 1)
        pdf.set_auto_page_break(auto=False) 
        pdf.add_page()
        
        # Xử lý Font
        current_dir = os.path.dirname(os.path.abspath(__file__))
        font_path = os.path.join(current_dir, "Roboto-Regular.ttf")
        font_path_b = os.path.join(current_dir, "Roboto-Bold.ttf")
        
        if os.path.exists(font_path) and os.path.exists(font_path_b):
            pdf.add_font("Roboto", "", font_path)
            pdf.add_font("Roboto", "B", font_path_b)
            current_font = "Roboto"
        else:
            current_font = "Arial"

        # --- HÀNG 1: LOGO & NAME ---
        try:
            bucket = storage_client.bucket(BUCKET_NAME)
            logo_blob = bucket.blob("dewoo_logo.png")
            pdf.image(logo_blob.download_as_bytes(), x=1, y=2, w=18)
        except:
            pdf.rect(1, 2, 18, 10)

        pdf.set_font(current_font, "B", 8.5)
        pdf.set_xy(20, 2)
        # Giảm chiều rộng multi_cell xuống 48mm để an toàn
        pdf.multi_cell(48, 4, item_name, align="L")

        # --- HÀNG 2: MÃ SP & SỐ LÔ (Đưa lên cao - y=16) ---
        y_technical = 16 # Tọa độ y mới, đưa lên gần hàng 1
        h_row = 7        # Chiều cao hàng kỹ thuật
        
        pdf.set_draw_color(0, 0, 0)
        pdf.set_line_width(0.2)
        pdf.rect(1, y_technical, 69, h_row) # Border bao quanh
        pdf.line(35, y_technical, 35, y_technical + h_row) # Vạch chia dọc

        pdf.set_font(current_font, "", 7)

        # Ô Mã sản phẩm nội bộ
        pdf.set_xy(2, y_technical)
        pdf.cell(10, h_row, "Mã SP:", align="L")
        pdf.set_xy(12, y_technical)
        pdf.cell(22, h_row, label_code, align="R")

        # Ô Số lô nội bộ
        pdf.set_xy(36, y_technical)
        pdf.cell(10, h_row, "Số lô:", align="L")
        pdf.set_xy(46, y_technical)
        pdf.cell(23, h_row, lot_number, align="R")

        # --- HÀNG 3: TRỐNG (Dưới y=23) ---
        # Phần này hiện tại để trống, bạn có thể thêm text vào đây sau này.

        # --- CỘT 3: MÃ QR (Bên phải) ---
        qr = qrcode.QRCode(version=1, box_size=10, border=1)
        qr.add_data(label_code)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        qr_io = BytesIO()
        qr_img.save(qr_io, format='PNG')
        pdf.image(qr_io.getvalue(), x=71, y=1, w=28)

        # --- XUẤT VÀ UPLOAD ---
        output_pdf = bytes(pdf.output())
        blob_path = f"test_labels/{label_code}.pdf"
        storage_client.bucket(BUCKET_NAME).blob(blob_path).upload_from_string(
            output_pdf, content_type="application/pdf"
        )
        
        return f"SUCCESS: {blob_path}"

    except Exception as e:
        import traceback
        print(traceback.format_exc())
        return f"System Error: {type(e).__name__}"

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True)
    if not data: return "JSON error", 400
    try:
        msg = generate_complex_label(data)
        return str(msg), 200
    except Exception as e:
        return f"Error: {str(e)}", 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))