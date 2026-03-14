import os
from flask import Flask, request, jsonify
from datetime import datetime
import sqlalchemy

app = Flask(__name__)

def connect_db():
    db_user= os.environ.get("DB_USER", "postgres")
    db_pass = os.environ.get("DB_PASS")
    db_name = os.environ.get("DB_NAME")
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
    po_id = data.get("po_id")
    selected_items = data.get("selected_items")

    if not gr_id:
        return jsonify({"error": "Missing gr_id"}), 400

    try:
        with engine.begin() as conn:
            create_grn_detail_query = sqlalchemy.text("""
                insert into goods_receipt_detail (
                    id,
                    parent_id,
                    item_id,
                    delivered_quantity
                    )
                select 
                    gen_random_uuid(),
                    :gr_id,
                    pod.item_id,
                    0
                from purchase_order_detail pod
                WHERE pod.parent_id = :po_id
                  AND (pod.status <> 'Đã giao đủ hàng' OR pod.status IS NULL)
                  AND pod.item_id = ANY(string_to_array(:selected_items, ' , '));
            """)
            result = conn.execute(create_grn_detail_query, {
                "gr_id": gr_id,
                "po_id": po_id,
                "selected_items": selected_items
            })
            
            print(f"SQL EXECUTION SUCCESS: {result.rowcount} rows inserted for PO: {po_id}")
        
        # --- GỌI APPSHEET API VÀO BẢNG SYNC EVENT ---
        if result.rowcount > 0:
            app_id = "aebd2b96-bf7a-4e4c-9643-200a935387ba"
            access_key = os.environ.get("WAREHOUSE_MODULE_SECRET_KEY")
            
            # URL trỏ vào bảng event để kích hoạt sync toàn cục
            url = f"https://api.appsheet.com/api/v2/apps/{app_id}/tables/appsheet_sync_event/Action"
            
            headers = {
                "ApplicationAccessKey": access_key,
                "Content-Type": "application/json"
            }
            
            payload = {
                "Action": "Add", # Dùng ADD để tạo biến động dữ liệu thực
                "Properties": {
                    "Locale": "vi-VN",
                    "Timezone": "SE Asia Standard Time"
                },
                "Rows": [
                    {
                        "id": f"SYNC_{datetime.now().strftime('%Y%m%d%H%M%S')}",
                        "created_at": datetime.now().isoformat()
                    }
                ]
            }

            api_res = requests.post(url, json=payload, headers=headers)
            print(f"AppSheet API Notify via Sync Event: {api_res.status_code}")

    except Exception as e:
        import traceback
        error_stack = traceback.format_exc()
        print(error_stack)
        print(f"ERROR: {str(e)}")
        return jsonify({"error": "Internal Server Error", "details": str(e)}), 500
          
    return jsonify({
        "status": "GR Details Updated Successfully", 
        "gr_id": gr_id
    }), 200