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

@app.route('/create-po', methods=['POST'])
def generate_po():
    expected_secret = os.environ.get("APPSHEET_SECRET")
    client_secret = request.headers.get("X-Custom-Auth")

    if not client_secret or client_secret != expected_secret:
        return jsonify({"error": "Unauthorized"}), 403
    
    
    data = request.get_json()
    print(f"RECEIVED DATA: {data}")
    if not data:
        return jsonify({"error": "Invalid JSON"}), 400
        
    pr_id = data.get("pr_id")
    po_created_by = data.get("po_created_by")

    try:
        with engine.begin() as conn:
            vendors_query = sqlalchemy.text("""
                SELECT DISTINCT vendor_id 
                FROM purchase_requisition_detail prd
                WHERE prd.parent_id = :id
            """)
            vendors = conn.execute(vendors_query, {"id": pr_id}).scalars().all()
            
            for vendor_id in vendors:
                check_po_query = sqlalchemy.text("""
                    SELECT id FROM purchase_order 
                    WHERE pr_id = :pr_id 
                      AND vendor_id = :v_id 
                      AND status = 'Mới tạo'
                    LIMIT 1
                """)
                existing_po = conn.execute(check_po_query, {"pr_id": pr_id, "v_id": vendor_id}).fetchone()
                
                if existing_po:
                    parent_id = existing_po[0]
                else:
                    insert_po_query = sqlalchemy.text("""
                        INSERT INTO purchase_order (pr_id, vendor_id, status, created_by, created_at)
                        VALUES (:pr_id, :vendor_id, 'Mới tạo', :created_by, NOW())
                        RETURNING id
                    """)
                    result = conn.execute(insert_po_query, {
                        "pr_id": pr_id, 
                        "vendor_id": vendor_id,
                        "created_by": po_created_by
                    })
                    parent_id = result.fetchone()[0]
                
                insert_po_query = sqlalchemy.text("""
                    INSERT INTO purchase_order (
                    pr_id, 
                    vendor_id,
                    status, 
                    created_by,
                    created_at
                    ) VALUES (
                        :pr_id, 
                        :vendor_id, 
                        'Mới tạo',
                        :po_created_by,
                        NOW())
                    RETURNING id
                """)
                result = conn.execute(insert_po_query, {
                    "pr_id": pr_id, 
                    "vendor_id": vendor_id,
                    "po_created_by": po_created_by
                })
                parent_id = result.fetchone()[0]
                
                insert_po_detail = sqlalchemy.text("""
                    INSERT INTO purchase_order_detail (
                        id,
                        parent_id,
                        item_id,
                        quantity,
                        unit_price,
                        total_amount,
                        estimated_delivery_date,
                        is_priority
                        )
                    SELECT
                        gen_random_uuid(),
                        :parent_id,
                        prd.item_id,
                        prd.quantity,
                        vp.unit_price,
                        (prd.quantity * vp.unit_price),
                        prd.expected_delivery_date,
                        prd.is_priority
                    FROM purchase_requisition_detail prd
                    JOIN vendor_price vp ON prd.item_id = vp.item_id AND vp.vendor_id = :vendor_id
                    WHERE 
                        prd.parent_id = :pr_id 
                        AND prd.vendor_id = :vendor_id
                        AND NOT EXISTS (
                          SELECT 1 FROM purchase_order_detail pod 
                          WHERE pod.parent_id = :parent_id 
                            AND pod.item_id = prd.item_id
                      )
                """)
                conn.execute(insert_po_detail, {
                    "parent_id": parent_id,
                    "pr_id": pr_id,
                    "vendor_id": vendor_id
                })
    except Exception as e:
        import traceback
        error_stack = traceback.format_exc()
        print(error_stack)
        print(f"ERROR: {str(e)}")
        return jsonify({"error": "Internal Server Error"}), 500
          
    return jsonify({"status": "PO Created Successfully", "pr_id": pr_id}), 200


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))