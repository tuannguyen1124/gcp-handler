import os
import qrcode
import pytz
from datetime import datetime
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
import traceback

# Google Drive API
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from google.auth import default

app = Flask(__name__)

# --- Khởi tạo Service ---
drive_service = None
def get_drive_service():
    global drive_service
    if drive_service is None:
        credentials, _ = default()
        drive_service = build('drive', 'v3', credentials=credentials)
    return drive_service

local_tz = pytz.timezone('Asia/Bangkok')

# --- LOGIC TẠO LABEL (GIỮ NGUYÊN KHÔNG THAY ĐỔI) ---
def generate_complex_label(qr_content, title_text, fields_data):
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    font_main, font_logo = "Arial", "Arial"
    try:
        f_reg = os.path.join(curr_dir, "Roboto-Regular.ttf")
        f_bold = os.path.join(curr_dir, "Roboto-Bold.ttf")
        f_logo = os.path.join(curr_dir, "Conthrax-SemiBold.otf")
        if os.path.exists(f_reg):
            pdf.add_font("Roboto", "", f_reg)
            pdf.add_font("Roboto", "B", f_bold)
            pdf.add_font("LogoFont", "", f_logo)
            font_main, font_logo = "Roboto", "LogoFont"
    except: pass

    # --- 1. VẼ KHUNG CỐ ĐỊNH ---
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)
    pdf.line(70, 1, 70, 29)
    pdf.line(1, 15, 70, 15)
    pdf.line(1, 22, 70, 22)

    # --- 2. LOGO DEWOO ---
    pdf.set_font(font_logo, "", 9)
    pdf.set_xy(2, 5)
    logo_w = pdf.get_string_width("DEWOO") + 3
    pdf.cell(logo_w, 6, "DEWOO", align="L")

    # --- 3. TIÊU ĐỀ (ITEM_LABEL) ---
    title_x = 2 + logo_w
    title_width = 70 - title_x - 2
    pdf.set_font(font_main, "B", 8)
    lines = pdf.multi_cell(title_width, 4, title_text, split_only=True)
    total_text_height = len(lines) * 3.8
    y_start = 1 + (14 - total_text_height) / 2
    pdf.set_xy(title_x, y_start)
    pdf.multi_cell(title_width, 3.8, title_text, align="L")

    # --- 4. LOGIC VẼ GRID ĐỘNG ---
    num_fields = len(fields_data)
    if num_fields >= 2: pdf.line(35, 15, 35, 22)
    if num_fields == 4: pdf.line(35, 22, 35, 29)

    # --- 5. ĐỔ DỮ LIỆU FIELDS ---
    for i in range(min(num_fields, 4)):
        field = fields_data[i]
        if num_fields == 1: x_pos, y_pos, w_cell = 1, 15, 69
        elif num_fields == 2: x_pos, y_pos, w_cell = (1 if i == 0 else 35), 15, 34
        elif num_fields == 3:
            if i < 2: x_pos, y_pos, w_cell = (1 if i == 0 else 35), 15, 34
            else: x_pos, y_pos, w_cell = 1, 22, 69
        else:
            row, col = i // 2, i % 2
            x_pos, y_pos, w_cell = (1 if col == 0 else 35), (15 if row == 0 else 22), 34

        pdf.set_font(font_main, "", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(15, 7, field.get("label", ""), align="L")
        
        pdf.set_font(font_main, "B", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(w_cell - 2, 7, str(field.get("value", "")), align="R")

    # --- 6. QR CODE ---
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(qr_content)
    qr.make(fit=True)
    img_qr = qr.make_image(fill_color="black", back_color="white").convert('RGB')
    qr_buffer = BytesIO()
    img_qr.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=71, y=1.5, w=27, h=27)

    return pdf.output()

@app.route('/generate-label', methods=['POST'])
def process_webhook():
    DRIVE_FOLDER_ID = os.environ.get("CUSTOM_LABEL_DRIVE_FOLDER_ID")
    expected_secret = os.environ.get("APPSHEET_SECRET")
    client_secret = request.headers.get("X-Custom-Auth")
    
    if not client_secret or client_secret != expected_secret:
        return jsonify({"error": "Unauthorized"}), 403
    
    data = request.get_json(silent=True) or {}
    qr_id = data.get("id")
    item_label = data.get("item_label")
    raw_fields = data.get("fields", [])

    # --- LOGIC QUAN TRỌNG: Lọc bỏ các field rỗng ---
    # Chỉ giữ lại những cặp mà label không trống và không phải giá trị rỗng của AppSheet
    fields = []
    for f in raw_fields:
        label = str(f.get("label", "")).strip()
        # Loại bỏ nếu label trống hoặc chứa placeholder chưa điền của AppSheet
        if label and not label.startswith("<<"):
            fields.append(f)
    # ----------------------------------------------

    if not qr_id or not item_label:
        return jsonify({"status": "error", "message": "Missing id or item_label"}), 400

    try:
        service = get_drive_service()
        # Gọi hàm tạo PDF với danh sách fields đã được lọc sạch
        pdf_bytes = generate_complex_label(str(qr_id), item_label, fields)
        
        media = MediaIoBaseUpload(BytesIO(pdf_bytes), mimetype='application/pdf')
        file_name = f"Label_{qr_id}.pdf"
        
        drive_file = service.files().create(
            body={'name': file_name, 'parents': [DRIVE_FOLDER_ID]},
            media_body=media, 
            fields='id', 
            supportsAllDrives=True
        ).execute()
        
        return jsonify({
            "status": "success", 
            "file_id": drive_file.get('id')
        }), 200

    except Exception as e:
        print(traceback.format_exc())
        return jsonify({"error": str(e)}), 500
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))