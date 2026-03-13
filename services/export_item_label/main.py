def generate_complex_label(data):
    item_name = data.get("item_name", "SẢN PHẨM TEST")
    label_code = data.get("label_code", "TEST-123456")

    # 1. Khởi tạo PDF
    pdf = FPDF(unit="mm", format=(100, 30))
    pdf.add_page()
    
    font_path = os.path.join(os.getcwd(), "Roboto-Regular.ttf")
    if os.path.exists(font_path):
        pdf.add_font("Roboto", "", font_path)
        pdf.add_font("Roboto", "B", font_path)
        current_font = "Roboto"
    else:
        current_font = "Arial" 

    # 2. Logo & Nội dung (Giữ nguyên logic vẽ của bạn)
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        logo_blob = bucket.blob("dewoo_logo.png")
        pdf.image(BytesIO(logo_blob.download_as_bytes()), x=2, y=5, w=18)
    except:
        pdf.rect(2, 5, 18, 18)

    pdf.set_font(current_font, "B", 10)
    pdf.set_xy(23, 5)
    pdf.multi_cell(52, 5, item_name, align="L")
    
    pdf.set_font(current_font, "", 8)
    pdf.set_xy(23, 22)
    pdf.cell(52, 5, f"Ma: {label_code}", align="L")

    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(label_code); qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=78, y=5, w=20)

    # --- SỬA LẠI ĐOẠN NÀY ĐỂ TRIỆT TIÊU LỖI BYTEARRAY ---
    # Xuất ra bytes nội bộ
    output_bytes = pdf.output()
    
    # Thực hiện Upload
    blob_name = f"test_labels/{label_code}.pdf"
    target_blob = bucket.blob(blob_name)
    target_blob.upload_from_string(output_bytes, content_type="application/pdf")
    
    # Trả về URL kiểu STRING thuần túy
    return str(target_blob.public_url)

@app.route('/generate-label', methods=['POST'])
def run_service():
    # Kiểm tra dữ liệu đầu vào
    if not request.is_json:
        return jsonify({"error": "Missing JSON in request"}), 400
    
    data = request.get_json()
    
    try:
        # CHỈ LẤY URL TRẢ VỀ
        result_url = generate_complex_label(data)
        
        # Tạo response sạch, không dính dáng đến đối tượng pdf
        return jsonify({
            "status": "success",
            "pdf_url": result_url
        }), 200
    except Exception as e:
        # Quan trọng: Ép kiểu e về string để tránh lỗi serialize nhị phân
        return jsonify({"error": str(e)}), 500