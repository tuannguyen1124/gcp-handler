import os
import qrcode
import pytz
import sqlalchemy
from datetime import datetime
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from PIL import Image

# Google Drive API Libraries
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from google.auth import default

app = Flask(__name__)

# Khởi tạo Google Drive Service
# Cloud Run sẽ tự động dùng Service Account mặc định
credentials, _ = default()
drive_service = build('drive', 'v3', credentials=credentials)

# CẤU HÌNH: Thay ID thư mục 'labels' của AppSheet vào đây
# ID nằm trên URL của trình duyệt: drive.google.com/drive/u/0/folders/YOUR_ID
DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID", "1gs6sifsbpYfDWQxLJN_fM7KzXUu8KPZs")

local_tz = pytz.timezone('Asia/Bangkok')

def connect_db():
    db_user = os.environ.get("DB_USER", "postgres")
    db_pass = os.environ.get("DB_PASS")
    db_name = os.environ.get("DB_NAME")
    instance_connection_name = os.environ.get("INSTANCE_CONNECTION_NAME")
    return sqlalchemy.create_engine(
        sqlalchemy.engine.url.URL.create(
            drivername="postgresql+pg8000",
            username=db_user,
            password=db_pass,
            database=db_name,
            query={"unix_sock": f"/cloudsql/{instance_connection_name}/.s.PGSQL.5432"}
        )
    )

engine = connect_db()

def generate_complex_label(qr_content, title_text, fields_data):
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        pdf.add_font("Roboto", "", os.path.join(curr_dir, "Roboto-Regular.ttf"))
        pdf.add_font("Roboto", "B", os.path.join(curr_dir, "Roboto-Bold.ttf"))
        pdf.add_font("LogoFont", "", os.path.join(curr_dir, "Conthrax-SemiBold.otf"))
        font_main, font_logo = "Roboto", "LogoFont"
    except:
        font_main, font_logo = "Arial", "Arial"

    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        
    pdf.line(70, 1, 70, 29)       

    pdf.set_font(font_logo, "", 10)
    pdf.set_xy(2, 5) 
    logo_w = pdf.get_string_width("DEWOO") + 2
    pdf.cell(logo_w, 6, "DEWOO", align="L")

    pdf.set_font(font_main, "B", 8)
    text_width = pdf.get_string_width(title_text)
    num_lines = max(1, int(text_width / (70 - (2 + logo_w + 1) - 1)) + 1)
    y_centered = 1 + (14 - (num_lines * 3.5)) / 2
    pdf.set_xy(2 + logo_w + 1, max(y_centered, 1.5))
    pdf.multi_cell(70 - (2 + logo_w + 1) - 1, 3.5, title_text, align="L")

    y_starts = [15, 22]
    h_row = 7
    for i, field in enumerate(fields_data[:4]):
        row_idx, col_idx = i // 2, i % 2
        y_pos = y_starts[row_idx]
        is_merged = (len(fields_data) == 1 and i == 0) or (len(fields_data) == 3 and i == 2)
        x_pos, width_cell = (1, 69) if is_merged else (1 if col_idx == 0 else 35, 34)
        pdf.line(1, y_pos, 70, y_pos)
        if not is_merged and col_idx == 1: pdf.line(35, y_pos, 35, y_pos + h_row)
        pdf.set_font(font_main, "", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(12, h_row, field.get("label", ""), align="L")
        pdf.set_font(font_main, "B", 7)
        pdf.set_xy(x_pos + 13, y_pos)
        pdf.cell(width_cell - 14, h_row, str(field.get("value", "")), align="R")
        if is_merged and len(fields_data) == 1: break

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
    """ 
    trường hợp không truyền gr_id vào request có nghĩa là tem này thuộc loại SX (SX) hoặc NKTP (nhập kho thành phẩm)
 
    2 trường hợp này sẽ xử lý sau, tem của 2 trường hợp này sẽ sinh ra sau khi qc 
    """
    data = request.get_json(silent=True) or {}
    gr_id = data.get("gr_id") 
    now_local = datetime.now(local_tz)

    if not gr_id:
        return jsonify({"status": "info", "message": "No gr_id"}), 200

    try:
        with engine.begin() as conn:
            query_details = sqlalchemy.text("""
                SELECT grd.id, grd.item_id, i.name as item_name, grd.delivered_quantity
                FROM goods_receipt_detail grd
                JOIN item i ON grd.item_id = i.id
                WHERE grd.parent_id = :gr_id
            """)
            details = conn.execute(query_details, {"gr_id": gr_id}).fetchall()

            for row in details:
                # 1. Chống trùng lặp (Idempotency)
                check_query = sqlalchemy.text("SELECT lot_id FROM goods_receipt_detail WHERE id = :id")
                existing_lot = conn.execute(check_query, {"id": row.id}).fetchone()
                if existing_lot and existing_lot[0]:
                    continue

                # 2. Ghi DB
                new_lot_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_lot (item_id, init_quantity, current_quantity, created_at, updated_at, type, status)
                    VALUES (:i_id, :qty, :qty, :now, :now, 'MH', 'WAITING_QC') RETURNING id
                """), {"i_id": row.item_id, "qty": row.delivered_quantity, "now": now_local}).fetchone()[0]

                conn.execute(sqlalchemy.text("UPDATE goods_receipt_detail SET lot_id = :lot_id WHERE id = :id"),
                             {"lot_id": new_lot_id, "id": row.id})

                label_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_label (item_id, goods_receipt_id, lot_id, type, status, created_at)
                    VALUES (:i_id, :gr_id, :lot_id, 'MH', 'PRINTED', :now) RETURNING id
                """), {"i_id": row.item_id, "gr_id": gr_id, "lot_id": new_lot_id, "now": now_local}).fetchone()[0]

                # 3. Tạo PDF
                dynamic_fields = [
                    {"label": "Mã SP:", "value": row.item_id},
                    {"label": "Số lô:", "value": new_lot_id},
                    {"label": "Ngày tạo:", "value": now_local.strftime("%d/%m/%Y %H:%M")}
                ]
                pdf_content = generate_complex_label(str(label_id), row.item_name, dynamic_fields)

                # 4. Upload lên Google Drive
                file_metadata = {
                    'name': f"{label_id}.pdf",
                    'parents': [DRIVE_FOLDER_ID]
                }
                media = MediaIoBaseUpload(BytesIO(pdf_content), mimetype='application/pdf')
                
                # Thực hiện upload
                drive_file = drive_service.files().create(
                    body=file_metadata,
                    media_body=media,
                    fields='id'
                ).execute()
                
                drive_id = drive_file.get('id')
                
                # 5. Cập nhật link xem PDF cho AppSheet
                # Link này cho phép AppSheet Viewer xem trực tiếp
                final_url = f"https://drive.google.com/uc?export=view&id={drive_id}"
                conn.execute(sqlalchemy.text("UPDATE item_label SET pdf_url = :url WHERE id = :id"),
                             {"url": final_url, "id": label_id})

        return jsonify({"status": "success", "message": "Labels generated and uploaded to Drive"}), 200

    except Exception as e:
        print(f"CRITICAL ERROR: {str(e)}")
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))