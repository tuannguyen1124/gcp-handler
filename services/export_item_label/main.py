import os
import qrcode
import pytz
import sqlalchemy
from sqlalchemy import bindparam  # Bắt buộc để fix lỗi expanding list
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

db_engine = None
def get_db_engine():
    global db_engine
    if db_engine is None:
        db_user = os.environ.get("DB_USER")
        db_pass = os.environ.get("DB_PASS")
        db_name = os.environ.get("DB_NAME")
        instance_connection_name = os.environ.get("INSTANCE_CONNECTION_NAME")
        db_url = sqlalchemy.engine.url.URL.create(
            drivername="postgresql+pg8000",
            username=db_user,
            password=db_pass,
            database=db_name,
            query={"unix_sock": f"/cloudsql/{instance_connection_name}/.s.PGSQL.5432"}
        )
        db_engine = sqlalchemy.create_engine(db_url)
    return db_engine

local_tz = pytz.timezone('Asia/Bangkok')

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
    pdf.rect(1, 1, 98, 28)     # Khung bao ngoài
    pdf.line(70, 1, 70, 29)    # Ngăn cách vùng QR bên phải
    pdf.line(1, 15, 70, 15)    # Đường kẻ ngang ngăn cách Title và Info
    pdf.line(1, 22, 70, 22)    # Đường kẻ ngang chia đôi 2 hàng Info (Border-bottom hàng 1)

    # --- 2. LOGO DEWOO ---
    pdf.set_font(font_logo, "", 11)
    pdf.set_xy(2, 5)
    logo_w = pdf.get_string_width("DEWOO") + 3
    pdf.cell(logo_w, 6, "DEWOO", align="L")

    # --- 3. CANH GIỮA ITEM_NAME (VERTICAL CENTER) ---
    title_x = 2 + logo_w
    title_width = 70 - title_x - 2
    pdf.set_font(font_main, "B", 8)
    lines = pdf.multi_cell(title_width, 4, title_text, split_only=True)
    total_text_height = len(lines) * 3.8
    y_start = 1 + (14 - total_text_height) / 2
    pdf.set_xy(title_x, y_start)
    pdf.multi_cell(title_width, 3.8, title_text, align="L")

    # --- 4. LOGIC VẼ GRID ĐỘNG (DYNAMIC BORDER) ---
    num_fields = len(fields_data)
    
    # Vẽ vách ngăn dọc cho Hàng 1 (Chỉ vẽ nếu có từ 2 fields trở lên)
    if num_fields >= 2:
        pdf.line(35, 15, 35, 22)
    
    # Vẽ vách ngăn dọc cho Hàng 2 (Chỉ vẽ nếu có đúng 4 fields)
    if num_fields == 4:
        pdf.line(35, 22, 35, 29)

    # --- 5. ĐỔ DỮ LIỆU VÀO Ô ---
    for i in range(min(num_fields, 4)):
        field = fields_data[i]
        
        # Xác định tọa độ và độ rộng ô dựa trên số lượng field
        if num_fields == 1:
            # Field duy nhất gộp cả hàng 1
            x_pos, y_pos, w_cell = 1, 15, 69
        elif num_fields == 2:
            # 2 fields chia đôi hàng 1
            x_pos, y_pos, w_cell = (1 if i == 0 else 35), 15, 34
        elif num_fields == 3:
            # Hàng 1 chia đôi (i=0,1), Hàng 2 gộp (i=2)
            if i < 2:
                x_pos, y_pos, w_cell = (1 if i == 0 else 35), 15, 34
            else:
                x_pos, y_pos, w_cell = 1, 22, 69
        else: # num_fields >= 4
            # Chia 2 hàng 2 cột
            row = i // 2
            col = i % 2
            x_pos, y_pos, w_cell = (1 if col == 0 else 35), (15 if row == 0 else 22), 34

        # In Label
        pdf.set_font(font_main, "", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(15, 7, field.get("label", ""), align="L")
        
        # In Value (Căn phải theo độ rộng ô tương ứng)
        pdf.set_font(font_main, "B", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(w_cell - 2, 7, str(field.get("value", "")), align="R")

    # --- 6. QR CODE (Giữ nguyên) ---
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(qr_content)
    qr.make(fit=True)
    img_qr = qr.make_image(fill_color="black", back_color="white").convert('RGB')
    qr_buffer = BytesIO()
    img_qr.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=71, y=1.5, w=27, h=27)

    return pdf.output()

@app.route('/generate-labels', methods=['POST'])
def process_webhook():
    DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID")
    expected_secret = os.environ.get("APPSHEET_SECRET")
    client_secret = request.headers.get("X-Custom-Auth")
    
    if not client_secret or client_secret != expected_secret:
        return jsonify({"error": "Unauthorized"}), 403
    
    data = request.get_json(silent=True) or {}
    gr_id = data.get("gr_id") 
    now_local = datetime.now(local_tz)

    if not gr_id:
        return jsonify({"status": "info", "message": "No gr_id"}), 200

    try:
        engine = get_db_engine()
        service = get_drive_service()
        
        with engine.begin() as conn:
            parent = conn.execute(sqlalchemy.text("SELECT po_id FROM goods_receipt WHERE id = :gr_id"), {"gr_id": gr_id}).fetchone()
            if not parent: return jsonify({"error": "GR Not Found"}), 404
            
            # --- LOGIC UPDATE: Ghép type_id.name với item.name ---
            details = conn.execute(sqlalchemy.text("""
                SELECT grd.id, grd.item_id, (it.name || ' - ' || i.name) as item_name, grd.delivered_quantity
                FROM goods_receipt_detail grd
                JOIN item i ON grd.item_id = i.id
                LEFT JOIN item_type it ON i.type_id = it.id
                WHERE grd.parent_id = :gr_id AND grd.lot_id IS NULL
            """), {"gr_id": gr_id}).fetchall()
            
            summary = {}
            for row in details:
                if row.item_id not in summary:
                    summary[row.item_id] = {"name": row.item_name, "qty": 0, "ids": []}
                summary[row.item_id]["qty"] += row.delivered_quantity
                summary[row.item_id]["ids"].append(row.id)

            for i_id, info in summary.items():
                # Tạo 1 Item Lot
                new_lot_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_lot (item_id, init_quantity, current_quantity, created_at, updated_at, type, status, source_id)
                    VALUES (:i_id, :qty, :qty, :now, :now, 'MH', 'WAITING_QC', :s_id) RETURNING id
                """), {"i_id": i_id, "qty": info["qty"], "now": now_local, "s_id": parent.po_id}).fetchone()[0]

                stmt_update = sqlalchemy.text("""
                    UPDATE goods_receipt_detail SET lot_id = :l_id WHERE id IN :ids
                """).bindparams(bindparam("ids", expanding=True))
                conn.execute(stmt_update, {"l_id": new_lot_id, "ids": info["ids"]})

                # Tạo Label
                label_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_label (item_id, goods_receipt_id, lot_id, type, status, created_at)
                    VALUES (:i_id, :gr_id, :lot_id, 'MH', 'NEW', :now) RETURNING id
                """), {"i_id": i_id, "gr_id": gr_id, "lot_id": new_lot_id, "now": now_local}).fetchone()[0]

                # In Tem gộp
                fields = [
                    {"label": "Mã SP:", "value": i_id},
                    {"label": "Số lô:", "value": new_lot_id},
                    {"label": "Ngày:", "value": now_local.strftime("%d/%m/%Y")}
                ]
                pdf_bytes = generate_complex_label(str(label_id), info["name"], fields)
                
                media = MediaIoBaseUpload(BytesIO(pdf_bytes), mimetype='application/pdf')
                drive_file = service.files().create(
                    body={'name': f"Label_{label_id}.pdf", 'parents': [DRIVE_FOLDER_ID]},
                    media_body=media, fields='id', supportsAllDrives=True
                ).execute()
                
                conn.execute(sqlalchemy.text("UPDATE item_label SET pdf_drive_id = :d_id WHERE id = :id"), 
                             {"d_id": drive_file.get('id'), "id": label_id})

        return jsonify({"status": "success", "processed_unique_items": len(summary)}), 200
    except Exception as e:
        print(traceback.format_exc())
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))