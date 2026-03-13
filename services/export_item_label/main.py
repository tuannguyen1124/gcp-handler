from flask import Flask, request, jsonify 
import os
from fpdf import FPDF
import qrcode
from PIL import Image
from io import BytesIO
from google.cloud import storage

@app.route('/generate-label', methods=['POST'])
def run_service():
  url = generate_complex_label()
  return jsonify({"pdf_url": url}), 200

def generate_complex_label():
    # 1. Khởi tạo PDF với kích thước tem 100x30mm
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    pdf.set_margins(1, 1, 1) # Margins nhỏ (1mm)
    
    # Tải logo từ Storage vào bộ nhớ
    client = storage.Client()
    bucket = client.bucket("item_label")
    blob = bucket.blob("dewoo_logo.png")
    logo_bytes = BytesIO(blob.download_as_bytes())

    # Chèn vào PDF bằng fpdf2
    pdf.image(logo_bytes, x=2, y=2, w=18)

    # 2. Định nghĩa dữ liệu
    item_name = "Tên Sản Phẩm Rất Dài Để Test Bố Cục"
    label_code = "QR-123456789"
    
    # --- PHẦN 1: LOGO (Bên trái) ---
    # Đặt tọa độ x, y cho logo
    x_logo = 2
    y_logo = 2
    logo_width = 18 # Kích thước logo thực tế (mm)
    pdf.image(logo_bytes, x=x_logo, y=y_logo, w=logo_width)

    # --- PHẦN 2: TÊN SẢN PHẨM (Giữa) ---
    # Đặt font chữ đậm cho tên sản phẩm
    pdf.set_font("Arial", "B", 10)
    
    # Tính tọa độ x cho tên sản phẩm
    x_name = x_logo + logo_width + 3 # Cách logo 3mm
    y_name = 2
    name_width = 52 # Chiều ngang phần tên sản phẩm (mm)
    name_height = 10 # Chiều cao mỗi dòng tên

    pdf.set_xy(x_name, y_name)
    
    # Dùng multi_cell để tên sản phẩm tự động xuống dòng nếu quá dài
    pdf.multi_cell(name_width, 5, f" {item_name}", align="L")
    
    # Thêm thông tin phụ (ví dụ: mã code dưới tên)
    pdf.set_font("Arial", "", 8)
    pdf.set_xy(x_name, y_name + name_height + 1)
    pdf.cell(name_width, 5, f" Code: {label_code}", align="L")

    # --- PHẦN 3: MÃ QR (Bên phải) ---
    # Tạo mã QR
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    # Lưu mã QR tạm thời
    qr_img_path = "temp_qr.png"
    qr_img.save(qr_img_path)

    # Tính tọa độ x cho mã QR
    x_qr = x_name + name_width + 3 # Cách tên 3mm
    y_qr = 2
    qr_width = 18 # Kích thước mã QR thực tế (mm)

    # Chèn mã QR vào PDF
    pdf.image(qr_img_path, x=x_qr, y=y_qr, w=qr_width)
    
    # Thêm văn bản nhỏ dưới mã QR
    pdf.set_xy(x_qr, y_qr + qr_width + 1)
    pdf.set_font("Arial", "", 6)
    pdf.cell(qr_width, 3, "Scan for info", align="C")

    # 3. Xóa file QR tạm thời
    os.remove(qr_img_path)

    # 4. Thay vì lưu file cục bộ, xuất PDF ra một chuỗi byte (Buffer)
    pdf_output = pdf.output(dest='S') # 'S' nghĩa là xuất ra dạng string/bytes
    
    # 5. Đẩy lên Google Cloud Storage
    bucket = client.bucket("item_label")
    blob = bucket.blob(f"labels/{label_code}.pdf") # Đặt tên file theo mã tem
    
    # Upload nội dung từ bộ nhớ
    blob.upload_from_string(pdf_output, content_type="application/pdf")
    
    # 6. Trả về link công khai hoặc link nội bộ cho AppSheet
    pdf_url = blob.public_url 
    print(f"File đã được tải lên: {pdf_url}")
    return pdf_url

# Gọi hàm để tạo tem
generate_complex_label()