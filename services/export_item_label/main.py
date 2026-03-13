import os
import qrcode
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage
from sqlalchemy import create_engine, text

app = Flask(__name__)
storage_client = storage.Client()
BUCKET_NAME = "item_label"

# Cấu hình engine kết nối Cloud SQL
engine = create_engine(f"postgresql+pg8000://{os.environ.get('DB_USER')}:{os.environ.get('DB_PASS')}@/{os.environ.get('DB_NAME')}?unix_sock=/cloudsql/{os.environ.get('INSTANCE_CONNECTION_NAME')}/.s.PGSQL.5432")

def generate_complex_label(qr_content, title_text, fields_data):
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.set_margins(1, 1, 1)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    pdf.add_font("Roboto", "", os.path.join(curr_dir, "Roboto-Regular.ttf"))
    pdf.add_font("Roboto", "B", os.path.join(curr_dir, "Roboto-Bold.ttf"))
    pdf.add_font("LogoFont", "", os.path.join(curr_dir, "Conthrax-SemiBold.otf"))

    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.3)
    pdf.rect(1, 1, 98, 28)        # Border bao quanh tem
    pdf.line(70, 1, 70, 29)       # Vách ngăn cột QR

    # --- HÀNG 1: LOGO & TITLE ---
    pdf.set_font("LogoFont", "", 10)
    pdf.set_xy(2, 5) 
    pdf.cell(15, 6, "DEWOO", align="L")

    pdf.set_font("Roboto", "B", 8.5)
    pdf.set_xy(18, 2)
    pdf.multi_cell(51, 4, title_text, align="L")

    # --- LOGIC GRID DYNAMIC (HÀNG 2 & 3) ---
    y_starts = [15, 22]
    h_row = 7
    total_fields = len(fields_data)

    # Chỉ xử lý nếu fields_data có dữ liệu
    if total_fields > 0:
        for i in range(min(total_fields, 4)):
            field = fields_data[i]
            row_idx = i // 2
            col_idx = i % 2
            y_pos = y_starts[row_idx]
            
            # Logic Merge: Hàng 2 merge nếu có 1 field, Hàng 3 merge nếu có 3 fields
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

            pdf.set_font("Roboto", "", 7)
            pdf.set_xy(x_pos + 1, y_pos)
            pdf.cell(12, h_row, field.get("label", ""), align="L")
            
            pdf.set_font("Roboto", "B", 7)
            pdf.set_xy(x_pos + 13, y_pos)
            pdf.cell(width_cell - 14, h_row, str(field.get("value", "")), align="R")
            
            if is_merged and total_fields == 1: break

    # --- CỘT 3: MÃ QR ---
    qr_io = BytesIO()
    qrcode.make(qr_content).save(qr_io, format='PNG')
    pdf.image(qr_io.getvalue(), x=70.5, y=1.5, w=27)

    return pdf.output()

@app.route('/generate-gr-labels', methods=['POST'])
def process_gr_webhook():
    """
    PAYLOAD MẪU TỪ APPSHEET BOT:
    {
       "gr_id": "<<[id]>>",
       "dynamic_fields": [
          {"label": "Mã SP:", "value": "<<[item_id].[item_code]>>"},
          {"label": "Số lô:", "value": "<<[lot_id]>>"}
       ]
    }
    """
    data = request.get_json(silent=True) or {}
    gr_id = data.get("gr_id") 
    fields_to_print = data.get("dynamic_fields", []) # Mặc định là list trống nếu ko truyền

    try:
        with engine.connect() as conn:
            if gr_id:
                # Kịch bản A: Có gr_id -> Tìm tất cả chi tiết phiếu nhập
                query = text("""
                    SELECT grd.item_id, i.name, grd.lot_id
                    FROM public.goods_receipt_detail grd
                    JOIN public.item i ON grd.item_id = i.id
                    WHERE grd.parent_id = :gr_id
                """)
                results = conn.execute(query, {"gr_id": gr_id}).fetchall()
            else:
                # Kịch bản B: Không có gr_id -> In tem lẻ từ thông tin đính kèm
                results = [data]

            for row in results:
                # 1. Trích xuất thông tin
                item_id = row.item_id if gr_id else data.get("item_id")
                lot_id = row.lot_id if gr_id else data.get("lot_id")
                item_name = row.name if gr_id else data.get("item_name", "N/A")

                # 2. Tạo bản ghi label mới trong Cloud SQL
                ins_q = text("""
                    INSERT INTO public.item_label (item_id, goods_receipt_id, lot_id, type, status, created_at)
                    VALUES (:i_id, :gr_id, :lot_id, 'MH', 'PRINTED', NOW()) RETURNING id
                """)
                res = conn.execute(ins_q, {"i_id": item_id, "gr_id": gr_id, "lot_id": lot_id})
                label_id = res.fetchone()[0]

                # 3. Tạo PDF (Sử dụng fields_to_print từ request, có thể trống)
                pdf_content = generate_complex_label(label_id, item_name, fields_to_print)
                
                # 4. Lưu vào Cloud Storage
                blob_name = f"labels/{label_id}.pdf"
                storage_client.bucket(BUCKET_NAME).blob(blob_name).upload_from_string(
                    bytes(pdf_content), content_type="application/pdf"
                )
            
            conn.commit()
        return jsonify({"status": "success", "count": len(results)}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))