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
        lot_number = str(data.get("lot_number", "LOT-2603-0123")) # Thêm số lô nếu có

        # 1. Khởi tạo PDF (100x30mm)
        pdf = FPDF(unit="mm", format=(100, 30))
        pdf.set_auto_page_break(auto=False) 
        pdf.add_page()
        
        # Xử lý Font
        current_dir = os.path.dirname(os.path.abspath(__file__))
        font_path = os.path.join(current_dir, "Roboto-Regular.ttf")
        if os.path.exists(font_path):
            pdf.add_font("Roboto", "", font_path)
            pdf.add_font("Roboto", "B", font_path)
            current_font = "Roboto"
        else:
            current_font = "Arial"

        # --- CẤU HÌNH GRID ---
        # Cột 1 & 2 chiếm từ x=5 đến x=70 (rộng 65mm)
        # Cột 3 (QR) chiếm từ x=72 đến x=97 (rộng 25mm)
        
        # Vẽ Border đen cho vùng nội dung (Cột 1 & 2)
        pdf.set_draw_color(0, 0, 0) # Màu đen
        pdf.set_line_width(0.3)
        pdf.rect(4, 2, 66, 26) # Vẽ khung bao quanh hàng 1 và hàng 2 bên trái

        # --- HÀNG 1: ICON & NAME ---
        # Cột 1: Icon
        try:
            bucket = storage_client.bucket(BUCKET_NAME)
            logo_blob = bucket.blob("dewoo_logo.png")
            pdf.image(logo_blob.download_as_bytes(), x=6, y=4, w=15)
        except:
            pdf.rect(6, 4, 15, 8)

        # Cột 2: Name
        pdf.set_font(current_font, "B", 9)
        pdf.set_xy(22, 4)
        # Giới hạn chiều rộng để không tràn sang cột QR
        pdf.multi_cell(46, 4, item_name, align="L")

        # --- HÀNG 2: MÃ SP & SỐ LÔ ---
        # Đường kẻ ngang chia 2 hàng nội bộ
        pdf.line(4, 15, 70, 15)
        
        pdf.set_font(current_font, "", 8)
        # Cột 1: Mã sản phẩm
        pdf.set_xy(6, 17)
        pdf.cell(30, 10, f"Mã SP: {label_code}", align="L")
        
        # Cột 2: Số lô
        pdf.set_xy(38, 17)
        pdf.cell(30, 10, f"Số lô: {lot_number}", align="L")

        # --- CỘT 3: MÃ QR (Chiếm cả 2 hàng) ---
        qr = qrcode.QRCode(version=1, box_size=10, border=1)
        qr.add_data(label_code)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        
        qr_io = BytesIO()
        qr_img.save(qr_io, format='PNG')
        pdf.image(qr_io.getvalue(), x=72, y=2.5, w=25)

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
        return f"Error: {str(e)}"

@app.route('/generate-label', methods=['POST'])
def run_service():
    data = request.get_json(silent=True)
    if not data: return "JSON rỗng", 400
        
    try:
        msg = generate_complex_label(data)
        return str(msg), 200
    except Exception as e:
        return f"Loi: {str(e)}", 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))