import os
import qrcode
import pytz
import sqlalchemy
from datetime import datetime
from flask import Flask, request, jsonify
from fpdf import FPDF
from io import BytesIO
from google.cloud import storage
from PIL import Image  # Cần thêm Pillow vào requirements.txt

app = Flask(__name__)
storage_client = storage.Client()
BUCKET_NAME = "item_label"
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

    # --- 1. LOGO DEWOO ---
    pdf.set_font(font_logo, "", 10)
    pdf.set_xy(2, 5) 
    logo_w = pdf.get_string_width("DEWOO") + 2
    pdf.cell(logo_w, 6, "DEWOO", align="L")

    # --- 2. TITLE (Tên sản phẩm - Xử lý co giãn cỡ chữ) ---
    x_title = 2 + logo_w + 1
    w_title = 70 - x_title - 1
    
    # Logic tự giảm cỡ chữ nếu tên quá dài
    title_font_size = 8
    if len(title_text) > 80: title_font_size = 7
    if len(title_text) > 120: title_font_size = 6
    
    pdf.set_font(font_main, "B", title_font_size)
    pdf.set_xy(x_title, 2)
    pdf.multi_cell(w_title, 3.2, title_text, align="L")

    # --- 3. DYNAMIC FIELDS ---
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

    # --- 4. MÃ QR (FIX LỖI SỌC ĐEN) ---
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=1)
    qr.add_data(qr_content)
    qr.make(fit=True)
    
    # Chuyển đổi sang ảnh Grayscale (L) để FPDF không bị nhầm lẫn kênh màu
    img_qr = qr.make_image(fill_color="black", back_color="white").convert('L')
    
    qr_buffer = BytesIO()
    img_qr.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    
    # Vẽ QR vào ô bên phải
    pdf.image(qr_buffer, x=71, y=1.5, w=27, h=27)

    return pdf.output()

# Các phần process_webhook và __main__ giữ nguyên như cũ...