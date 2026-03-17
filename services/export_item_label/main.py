import os
import qrcode
import pytz
import sqlalchemy
from datetime import datetime
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from PIL import Image
import traceback

# Google Drive API
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from google.auth import default

app = Flask(__name__)

# Khởi tạo Drive Service (Lazy initialization để tránh lỗi khi khởi động)
drive_service = None

def get_drive_service():
    global drive_service
    if drive_service is None:
        credentials, _ = default()
        drive_service = build('drive', 'v3', credentials=credentials)
    return drive_service

# Biến toàn cục cho DB Engine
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
    
    # Logic Load Font an toàn
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    font_main, font_logo = "Arial", "Arial"
    
    try:
        # Đường dẫn tới các file font
        f_reg = os.path.join(curr_dir, "Roboto-Regular.ttf")
        f_bold = os.path.join(curr_dir, "Roboto-Bold.ttf")
        f_logo = os.path.join(curr_dir, "Conthrax-SemiBold.otf")

        if os.path.exists(f_reg) and os.path.exists(f_bold) and os.path.exists(f_logo):
            pdf.add_font("Roboto", "", f_reg)
            pdf.add_font("Roboto", "B", f_bold)
            pdf.add_font("LogoFont", "", f_logo)
            font_main, font_logo = "Roboto", "LogoFont"
        else:
            print(f"Warning: Fonts not found at {curr_dir}. Using fallback fonts.")
    except Exception as e:
        print(f"Error loading fonts: {e}")

    # --- Vẽ nhãn (Giữ nguyên logic của bạn) ---
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        
    pdf.line(70, 1, 70, 29)       

    pdf.set_font(font_logo, "", 10)
    pdf.set_xy(2, 5) 
    logo_w = pdf.get_string_width("DEWOO") + 2
    pdf.cell(logo_w, 6, "DEWOO", align="L")

    pdf.set_font(font_main, "B", 8)
    pdf_w_title = 70 - (2 + logo_w + 1) - 1
    pdf.set_xy(2 + logo_w + 1, 3)
    pdf.multi_cell(pdf_w_title, 3.5, title_text, align="L")

    y_starts = [15, 22]
    pdf.line(35, 15, 35, 22)
    for i, field in enumerate(fields_data[:4]):
        row_idx, col_idx = i // 2, i % 2
        y_pos = y_starts[row_idx]
        is_merged = (len(fields_data) == 1 and i == 0) or (len(fields_data) == 3 and i == 2)
        x_pos, width_cell = (1, 69) if is_merged else (1 if col_idx == 0 else 35, 34)
        pdf.line(1, y_pos, 70, y_pos)
        pdf.set_font(font_main, "", 7)
        pdf.set_xy(x_pos + 1, y_pos)
        pdf.cell(12, 7, field.get("label", ""), align="L")
        pdf.set_font(font_main, "B", 7)
        pdf.set_xy(x_pos + 13, y_pos)
        pdf.cell(width_cell - 14, 7, str(field.get("value", "")), align="R")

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
    
    print(f"DEBUG: Webhook gọi với Folder ID: {DRIVE_FOLDER_ID}")
    
    if not DRIVE_FOLDER_ID:
        print("ERROR: Không tìm thấy DRIVE_FOLDER_ID trong biến môi trường!")
        return jsonify({"error": "Config error"}), 500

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
            query_parent = sqlalchemy.text("""
                SELECT po_id, qc_report_id, type 
                FROM goods_receipt 
                WHERE id = :gr_id
            """)
            parent = conn.execute(query_parent, {"gr_id": gr_id}).fetchone()
            if not parent:
                return jsonify({"status": "error", "message": "Goods Receipt not found"}), 404
            
            query_details = sqlalchemy.text("""
                SELECT grd.id, grd.item_id, i.name as item_name, grd.delivered_quantity
                FROM goods_receipt_detail grd
                JOIN item i ON grd.item_id = i.id
                WHERE grd.parent_id = :gr_id
            """)
            details = conn.execute(query_details, {"gr_id": gr_id}).fetchall()

            item_summary = {}
            for row in details:
                # Kiểm tra nếu dòng này đã có lot_id rồi thì bỏ qua (chống trùng lặp khi retry webhook)
                check = conn.execute(sqlalchemy.text("SELECT lot_id FROM goods_receipt_detail WHERE id = :id"), {"id": row.id}).fetchone()
                if check and check[0]: 
                    continue
                
                i_id = row.item_id
                if i_id not in item_summary:
                    item_summary[i_id] = {
                        "total_qty": 0,
                        "item_name": row.item_name,
                        "detail_ids": [] # Lưu lại danh sách ID để update ngược lại sau
                    }
                item_summary[i_id]["total_qty"] += row.delivered_quantity
                item_summary[i_id]["detail_ids"].append(row.id)

            # BƯỚC 2: Thực thi ghi dữ liệu vào Database cho từng nhóm Item đã gom
            for item_id, info in item_summary.items():
                source_id = parent.po_id
                qty = info["total_qty"]
                
                # 2.1 Tạo 1 Item Lot duy nhất cho mã hàng này trong GR hiện tại
                new_lot_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_lot (
                        item_id, init_quantity, current_quantity, 
                        created_at, updated_at, type, status, 
                        source_id
                    )
                    VALUES (
                        :i_id, :qty, :qty, 
                        :now, :now, 'MH', 'WAITING_QC', 
                        :s_id
                    ) RETURNING id
                """), {
                    "i_id": item_id, 
                    "qty": qty, 
                    "now": now_local,
                    "s_id": source_id
                }).fetchone()[0]

                # 2.2 Cập nhật lot_id cho tất cả các dòng detail có cùng item_id đó
                conn.execute(sqlalchemy.text("""
                    UPDATE goods_receipt_detail 
                    SET lot_id = :lot_id 
                    WHERE id IN :id_list
                """), {"lot_id": new_lot_id, "id_list": tuple(info["detail_ids"])})

                # 2.3 Tạo 1 Label (Tem) đại diện cho cả lô hàng của sản phẩm đó trong lượt nhập này
                # Nếu bạn muốn mỗi dòng con vẫn 1 tem thì đưa vào vòng lặp info["detail_ids"]
                label_id = conn.execute(sqlalchemy.text("""
                    INSERT INTO item_label (item_id, goods_receipt_id, lot_id, type, status, created_at)
                    VALUES (:i_id, :gr_id, :lot_id, 'MH', 'NEW', :now) RETURNING id
                """), {
                    "i_id": item_id, 
                    "gr_id": gr_id, 
                    "lot_id": new_lot_id, 
                    "now": now_local
                }).fetchone()[0]

                # 2.4 Sinh PDF và Upload lên Drive
                dynamic_fields = [
                    {"label": "Mã SP:", "value": item_id},
                    {"label": "Số lô:", "value": new_lot_id},
                    {"label": "Tổng SL:", "value": f"{qty} (Gộp)"},
                    {"label": "Ngày tạo:", "value": now_local.strftime("%d/%m/%Y %H:%M")}
                ]
                pdf_content = generate_complex_label(str(label_id), info["item_name"], dynamic_fields)

                file_metadata = {'name': f"Label_{label_id}_{item_id}.pdf", 'parents': [DRIVE_FOLDER_ID]}
                media = MediaIoBaseUpload(BytesIO(pdf_content), mimetype='application/pdf')
                
                drive_file = service.files().create(body=file_metadata, media_body=media, fields='id', supportsAllDrives=True).execute()
                drive_id = drive_file.get('id')
                
                conn.execute(sqlalchemy.text("UPDATE item_label SET pdf_drive_id = :drive_id WHERE id = :id"), {"drive_id": drive_id, "id": label_id})

        return jsonify({"status": "success", "message": f"Processed {len(item_summary)} unique items"}), 200
    except Exception as e:
        # In chi tiết lỗi và vị trí dòng bị lỗi (traceback) ra console
        error_msg = traceback.format_exc()
        print(f"CRITICAL ERROR:\n{error_msg}") 
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/health', methods=['GET'])
def health_check():
    return "OK", 200

if __name__ == "__main__":
    # Quan trọng: Lấy port từ env để Cloud Run không báo lỗi
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)