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

        # --- CẤU HÌNH KHUNG & ĐƯỜNG KẺ ---
        pdf.set_draw_color(0, 0, 0)
        pdf.set_line_width(0.3)
        
        # 2. Vẽ Border bao quanh toàn bộ file (cách mép 1mm)
        pdf.rect(1, 1, 98, 28) 
        
        # 3. Vẽ đường dọc chia đôi vùng nội dung (x=70) và vùng QR (x=70 đến 99)
        pdf.line(70, 1, 70, 29)

        # --- HÀNG 1: LOGO & NAME (y=1 đến y=15) ---
        try:
            bucket = storage_client.bucket(BUCKET_NAME)
            logo_blob = bucket.blob("dewoo_logo.png")
            pdf.image(logo_blob.download_as_bytes(), x=2, y=2, w=15)
        except:
            pdf.rect(2, 2, 15, 8)

        pdf.set_font(current_font, "B", 8.5)
        pdf.set_xy(18, 2)
        pdf.multi_cell(50, 4, item_name, align="L")

        # --- CHIA ĐỀU HÀNG 2 VÀ HÀNG 3 (Độ cao mỗi hàng là 7mm) ---
        # Hàng 2: y=15 đến y=22
        # Hàng 3: y=22 đến y=29
        h_equal = 7 
        
        # Vẽ đường kẻ ngang phân tách Hàng 1 và Hàng 2
        pdf.line(1, 15, 70, 15)
        # Vẽ đường kẻ ngang phân tách Hàng 2 và Hàng 3
        pdf.line(1, 22, 70, 22)

        pdf.set_font(current_font, "", 7)

        # --- HÀNG 2: MÃ SP & SỐ LÔ (y=15) ---
        pdf.line(35, 15, 35, 22) # Vạch chia dọc giữa Mã SP và Lô
        
        # Ô Mã sản phẩm
        pdf.set_xy(2, 15)
        pdf.cell(8, h_equal, "Mã SP:", align="L")
        pdf.set_xy(10, 15)
        pdf.cell(24, h_equal, label_code, align="R")

        # Ô Số lô
        pdf.set_xy(36, 15)
        pdf.cell(8, h_equal, "Số lô:", align="L")
        pdf.set_xy(44, 15)
        pdf.cell(25, h_equal, lot_number, align="R")

        # --- HÀNG 3: TRỐNG DỰ PHÒNG (y=22) ---
        # Hiện tại để trống, độ cao 7mm bằng hàng trên
        pdf.set_xy(2, 22)
        # pdf.cell(67, h_equal, "Thông tin bổ sung...", align="L") 

        # --- CỘT 3: MÃ QR (Chiếm trọn bên phải đường kẻ dọc) ---
        qr = qrcode.QRCode(version=1, box_size=10, border=1)
        qr.add_data(label_code)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        qr_io = BytesIO()
        qr_img.save(qr_io, format='PNG')
        # Căn giữa QR trong ô bên phải
        pdf.image(qr_io.getvalue(), x=70.5, y=1.5, w=27)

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