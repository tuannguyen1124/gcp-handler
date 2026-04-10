import os
from flask import Flask, request, jsonify
from datetime import datetime
import sqlalchemy

app = Flask(__name__)

def connect_db():
    db_user= os.environ.get("DB_USER", "postgres")
    db_pass = os.environ.get("DB_PASS")
    db_name = os.environ.get("DB_NAME_DEV")
    instance_connection_name = os.environ.get("INSTANCE_CONNECTION_NAME")
    engine = sqlalchemy.create_engine(
        sqlalchemy.engine.url.URL.create(
            drivername="postgresql+pg8000",
            username=db_user,
            password=db_pass,
            database=db_name,
            query={"unix_sock": f"/cloudsql/{instance_connection_name}/.s.PGSQL.5432"}
        )
    )
    return engine

engine = connect_db()

@app.route('/create-grn', methods=['POST'])
def generate_gr():
    expected_secret = os.environ.get("APPSHEET_SECRET")
    client_secret = request.headers.get("X-Custom-Auth")
    
    if not client_secret or client_secret != expected_secret:
        return jsonify({"error": "Unauthorized"}), 403
    
    data = request.get_json()
    print(f"RECEIVED DATA: {data}")
    if not data:
        return jsonify({"error": "Invalid JSON"}), 400
        
    gr_id = data.get("gr_id")
    req_type = data.get("type") # 'MH' hoặc 'QC'
    selected_items = data.get("selected_items")

    if not gr_id:
        return jsonify({"error": "Missing gr_id"}), 400

    try:
        with engine.begin() as conn:
            # --- TRƯỜNG HỢP 1: MUA HÀNG (MH) ---
            if req_type == 'MH':
                po_id = data.get("po_id")
                query = sqlalchemy.text("""
                    INSERT INTO goods_receipt_detail (id, parent_id, item_id, delivered_quantity)
                    SELECT 
                        gen_random_uuid(),
                        :gr_id,
                        pod.item_id,
                        0
                    FROM purchase_order_detail pod
                    WHERE pod.parent_id = :po_id
                      AND (pod.status <> 'Đã giao đủ hàng' OR pod.status IS NULL)
                      AND pod.item_id = ANY(string_to_array(:selected_items, ' , '));
                """)
                params = {"gr_id": gr_id, "po_id": po_id, "selected_items": selected_items}

            # --- TRƯỜNG HỢP 2: KIỂM ĐỊNH (QC) ---
            elif req_type == 'QC':
                qc_id = data.get("qc_id")
                # Vì QC chỉ có 1 item, ta dùng dấu bằng trực tiếp cho tối ưu
                query = sqlalchemy.text("""
                    INSERT INTO goods_receipt_detail (id, parent_id, item_id, lot_id, delivered_quantity,qc_status)
                    SELECT 
                        gen_random_uuid(),
                        :gr_id,
                        qcr.item_id,
                        qcr.item_lot_id,
                        qcr.passed_quantity,
                        'CHECKED'
                    FROM qc_report qcr
                    WHERE qcr.id = :qc_id
                      AND qcr.item_id = :selected_items; 
                """)
                params = {"gr_id": gr_id, "qc_id": qc_id, "selected_items": selected_items}
            
            else:
                return jsonify({"error": "Invalid type. Must be MH or QC"}), 400

            # Thực thi câu lệnh
            result = conn.execute(query, params)
            print(f"SQL SUCCESS: {result.rowcount} rows inserted for Type: {req_type}")

    except Exception as e:
        import traceback
        print(traceback.format_exc())
        return jsonify({"error": "Internal Server Error", "details": str(e)}), 500
          
    return jsonify({
        "status": "GR Details Updated Successfully", 
        "gr_id": gr_id,
        "type": req_type
    }), 200
    
if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))