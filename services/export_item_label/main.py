import os
import qrcode
import pytz
import sqlalchemy
from datetime import datetime
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage
from sqlalchemy import create_engine, text

app = Flask(__name__)
storage_client = storage.Client()
BUCKET_NAME = "item_label"

# Cấu hình Múi giờ
local_tz = pytz.timezone('Asia/Bangkok')

def connect_db():
    """Khởi tạo engine kết nối Cloud SQL theo cấu trúc chuẩn Unix Socket"""
    db_user = os.environ.get("DB_USER")
    db_pass = os.environ.get("DB_PASS")
    db_name = os.environ.get("DB_NAME")
    instance_connection_name = os.environ.get("INSTANCE_CONNECTION_NAME")
    
    url = sqlalchemy.engine.url.URL.create(
        drivername="postgresql+pg8000",
        username=db_user,
        password=db_pass,
        database=db_name,
        query={"unix_sock": f"/cloudsql/{instance_connection_name}/.s.PGSQL.5432"}
    )
    return create_engine(url)

# Khởi tạo engine toàn cục
engine = connect_db()

def generate_complex_label(qr_content, title_text, fields_data):
    """Hàm vẽ PDF tem 100x30mm"""
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Nạp font (Đảm bảo file font tồn tại trong cùng thư mục dịch vụ)
    try:
        pdf.add_font("Roboto", "", os.path.join(curr_dir, "Roboto-Regular.ttf"))
        pdf.add_font("Roboto", "B", os.path.join(curr_dir, "Roboto-Bold.ttf"))
        pdf.add_font("LogoFont", "", os.path.join(curr_dir, "Conthrax-SemiBold.otf"))
        font_main = "Roboto"
        font_logo = "LogoFont"
    except:
        font_main = "Arial"
        font_logo = "Arial"

    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        # Border bao quanh tem
    pdf.line(70, 1, 70, 29)       # Vách ngăn cột QR

    # --- HÀNG 1: LOGO & TITLE ---
    pdf.set_font(font_logo, "", 10)
    pdf.set_xy(2, 5) 
    pdf.cell(15, 6, "DEWOO", align="L")

    pdf.set_font(font_main, "B", 8.5)
    pdf.set_xy(18, 2)
    pdf.multi_cell(51, 4, title_text, align="L")

    # --- HÀNG 2 & 3: DYNAMIC FIELDS ---
    y_starts = [15, 22]
    h_row = 7
    total_fields = len(fields_data)

    if total_fields > 0:
        for i in range(min(total_fields, 4)):
            field = fields_data[i]
            row_idx = i // 2
            col_idx = i % 2
            y_pos = y_starts[row_idx]
            
            # Logic Merge Cell
            is_merged = (total_fields == 1 and i == 0) or (total_fields == 3 and i == 2)
            
            if is_merged:
                x_pos = 1
                width_cell = 69
                pdf.line(1, y_pos, 70, y_pos)
            else:
                x_pos = 1 if col_idx == 0 else 35
                width_cell = 34
                pdf.line(1, y_pos, 70, y_pos)
                if col_idx == 1: pdf.line(35, y_pos, 35, y_pos + h_row)

            pdf.set_font(font_main, "", 7)
            pdf.set_xy(x_pos + 1, y_pos)
            pdf.cell(12, h_row, field.get("label", ""), align="L")
            
            pdf.set_font(font_main, "B", 7)
            pdf.set_xy(x_pos + 13, y_pos)
            pdf.cell(width_cell - 14, h_row, str(field.get("value", "")), align="R")
            
            if is_merged and total_fields == 1: break

    # --- CỘT 3: MÃ QR ---
    qr_io = BytesIO()
    qrcode.make(qr_content).save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=70.5, y=1.5, w=27)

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

    try:
        # Sử dụng engine.begin() để tự động COMMIT/ROLLBACK trong một transaction
        with engine.begin() as conn:
            if gr_id:
                # --- KỊCH BẢN A: PHIẾU NHẬP KHO (MH) ---
                
                # 1. Tìm chi tiết phiếu nhập (parent_id là id của goods_receipt)
                query_details = text("""
                    SELECT grd.id as detail_id, grd.item_id, i.name as item_name, grd.delivered_quantity
                    FROM public.goods_receipt_detail grd
                    JOIN public.item i ON grd.item_id = i.id
                    WHERE grd.parent_id = :gr_id
                """)
                details = conn.execute(query_details, {"gr_id": gr_id}).fetchall()

                if not details:
                    return jsonify({"status": "warning", "message": f"No details found for GR {gr_id}"}), 200

                processed_count = 0
                for row in details:
                    # 2. Tạo bản ghi item_lot cho từng GR Detail
                    ins_lot = text("""
                        INSERT INTO public.item_lot (item_id, init_quantity, current_quantity, created_at, updated_at, type, status)
                        VALUES (:i_id, :qty, :qty, :now, :now, 'MH', 'WAITING_QC')
                        RETURNING id
                    """)
                    res_lot = conn.execute(ins_lot, {
                        "i_id": row.item_id,
                        "qty": row.delivered_quantity,
                        "now": now_local
                    })
                    new_lot_id = res_lot.fetchone()[0]

                    # 3. Cập nhật lot_id ngược lại vào goods_receipt_detail
                    conn.execute(text("""
                        UPDATE public.goods_receipt_detail SET lot_id = :lot_id WHERE id = :detail_id
                    """), {"lot_id": new_lot_id, "detail_id": row.detail_id})

                    # 4. Tạo bản ghi item_label (loại MH)
                    ins_label = text("""
                        INSERT INTO public.item_label (item_id, goods_receipt_id, lot_id, type, status, created_at)
                        VALUES (:i_id, :gr_id, :lot_id, 'MH', 'PRINTED', :now)
                        RETURNING id
                    """)
                    res_label = conn.execute(ins_label, {
                        "i_id": row.item_id,
                        "gr_id": gr_id,
                        "lot_id": new_lot_id,
                        "now": now_local
                    })
                    label_id = res_label.fetchone()[0]

                    # 5. Cấu hình các trường hiển thị trên Tem
                    dynamic_fields = [
                        {"label": "Mã SP:", "value": row.item_id},
                        {"label": "Số lô:", "value": new_lot_id},
                        {"label": "Ngày tạo:", "value": now_local.strftime("%d/%m/%Y %H:%M")}
                    ]

                    # 6. Tạo PDF và Upload lên Google Cloud Storage
                    pdf_content = generate_complex_label(label_id, row.item_name, dynamic_fields)
                    storage_client.bucket(BUCKET_NAME).blob(f"labels/{label_id}.pdf").upload_from_string(
                        bytes(pdf_content), content_type="application/pdf"
                    )
                    processed_count += 1
                
                return jsonify({"status": "success", "message": f"Processed {processed_count} items for GR {gr_id}"}), 200

            else:
                # --- KỊCH BẢN B: TẠO TEM SX HOẶC NKTP ---
                # Logic này sẽ được cập nhật khi có quy trình QC thành phẩm
                # Bạn sẽ thực hiện tương tự: Tạo Lot -> Cập nhật Record -> Tạo Label PDF
                return jsonify({"status": "info", "message": "SX/NKTP logic pending (trigger after QC)"}), 200

    except Exception as e:
        import traceback
        error_log = traceback.format_exc()
        print(error_log)
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))