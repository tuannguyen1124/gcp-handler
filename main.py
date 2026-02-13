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

def get_base_count(conn):
    query = sqlalchemy.text("""
        SELECT COUNT(*) FROM purchase_order 
        WHERE TO_CHAR(created_at, 'YYMM') = TO_CHAR(CURRENT_DATE, 'YYMM')
    """)
    return conn.execute(query).scalar() or 0

@app.route('/generate-po', methods=['POST'])
def generate_po():
    data = request.json
    pr_id = data.get("pr_id")
    po_created_by = data.get("po_created_by")
    
    
    if not pr_id:
        return jsonify({"error": "Missing pr_id"}), 400

    engine = connect_db()
    yymm = datetime.now().strftime("%y%m")

    try:
        with engine.begin() as conn:
            vendors_query = sqlalchemy.text("""
                SELECT DISTINCT vendor_id 
                FROM purchase_requisition_detail 
                WHERE pr_id = :id
            """)
            vendors = conn.execute(vendors_query, {"id": pr_id}).scalars().all()
            
            current_count = get_base_count(conn)
            
            for vendor_id in vendors:
                current_count += 1 
                
                po_id = f"PO-{yymm}-{str(current_count).zfill(4)}"
                
                insert_po_query = sqlalchemy.text("""
                    INSERT INTO purchase_order (
                    id, 
                    pr_id, 
                    vendor_id,
                    status, 
                    created_by,
                    created_at
                    ) VALUES (
                        :po_id, 
                        :pr_id, 
                        :vendor_id, 
                        'Mới tạo',
                        :po_created_by,
                        NOW())
                """)
                conn.execute(insert_po_query, {
                    "po_id": po_id, 
                    "pr_id": pr_id, 
                    "vendor_id": vendor_id,
                    "po_created_by": po_created_by
                })
                
                insert_po_detail = sqlalchemy.text("""
                    INSERT INTO purchase_order_detail (
                        id,
                        po_id,
                        item_id,
                        quantity,
                        unit_price,
                        total_amount)
                    SELECT
                        gen_random_uuid(),
                        :po_id,
                        item_id,
                        quantity,
                        unit_price,
                        quantity * unit_price
                    FROM purchase_requisition_detail
                    WHERE 
                        pr_id = :pr_id 
                        AND vendor_id = :vendor_id
                """)
                conn.execute(insert_po_detail, {
                    "po_id": po_id,
                    "pr_id": pr_id,
                    "vendor_id": vendor_id
                })
            conn.commit() 
    except Exception as e:
        print(f"ERROR: {e}")
        return jsonify({"error": "Internal Server Error"}), 500
          
    return jsonify({"status": "PO Created Successfully", "pr_id": pr_id}), 200

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))