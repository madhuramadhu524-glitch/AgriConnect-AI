import os
import uuid
from decimal import Decimal, InvalidOperation
from functools import wraps
from werkzeug.utils import secure_filename
from flask import (
    Flask, jsonify, session, redirect, url_for, render_template,
    request, flash, current_app
)
from database import get_db_connection
from config import Config
from backend.routes.auth import auth
from backend.services.market_service import get_market_prices

app = Flask(__name__, template_folder="frontend/templates",
            static_folder="frontend/static")
app.config.from_object(Config)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = os.path.join(app.static_folder, "images", "products")
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
app.register_blueprint(auth, url_prefix="/auth")
from backend.ai_market import ai_market_bp
app.register_blueprint(ai_market_bp)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("auth.login"))
            if session.get("role") not in roles:
                return "Access Denied", 403
            return view(*args, **kwargs)
        return wrapped
    return decorator

def db_or_error():
    connection = get_db_connection()
    if connection is None:
        return None
    return connection

def save_product_image(file):
    if not file or not file.filename:
        return None
    filename = secure_filename(file.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Upload PNG, JPG, JPEG or WEBP images only.")
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(app.config["UPLOAD_FOLDER"], unique_name))
    return f"images/products/{unique_name}"

def as_decimal(value, label, allow_zero=False):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Enter a valid {label}.")
    if not result.is_finite() or result < 0 or (not allow_zero and result == 0):
        raise ValueError(f"{label.capitalize()} must be {'zero or greater' if allow_zero else 'greater than zero'}.")
    return result

@app.route("/")
def home():
    return redirect(url_for("auth.login"))

@app.route("/test-db")
def test_db():
    connection = db_or_error()
    if connection is None:
        return jsonify(status="error", message="Database connection failed"), 500
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS database_name")
            row = cursor.fetchone()
        return jsonify(status="success", database=row["database_name"])
    finally:
        connection.close()

# ---------------- FARMER ----------------
@app.route("/farmer/dashboard")
@role_required("farmer")
def farmer_dashboard():
    connection = db_or_error()
    if connection is None: return "Database connection failed", 500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT u.user_id,u.name,u.email,u.phone,u.preferred_language,
                         fp.location,fp.farming_details
                         FROM users u LEFT JOIN farmer_profiles fp ON fp.farmer_id=u.user_id
                         WHERE u.user_id=%s""", (session["user_id"],))
            farmer = c.fetchone()
            c.execute("SELECT COUNT(*) AS total FROM products WHERE farmer_id=%s", (session["user_id"],))
            product_count = c.fetchone()["total"]
            c.execute("""SELECT COUNT(*) AS total FROM bids b JOIN products p ON p.product_id=b.product_id
                         WHERE p.farmer_id=%s AND b.status='pending'""", (session["user_id"],))
            pending_bids = c.fetchone()["total"]
            c.execute("SELECT COALESCE(SUM(total_amount),0) AS total FROM transactions WHERE farmer_id=%s AND status='completed'", (session["user_id"],))
            sales = c.fetchone()["total"]
        return render_template("farmer/dashboard.html", farmer=farmer,
                               product_count=product_count, pending_bids=pending_bids, sales=sales)
    finally: connection.close()

@app.route("/farmer/add-product", methods=["GET", "POST"])
@role_required("farmer")
def add_product():
    if request.method == "GET":
        return render_template("farmer/add_product.html")
    connection = db_or_error()
    if connection is None: return "Database connection failed", 500
    image_path = None
    try:
        crop = request.form.get("crop_name", "").strip()
        description = request.form.get("description", "").strip()
        unit = request.form.get("unit", "").strip()
        quality = request.form.get("quality", "").strip()
        if not crop or not unit:
            return "Crop name and unit are required.", 400
        quantity = as_decimal(request.form.get("quantity"), "quantity")
        expected = as_decimal(request.form.get("expected_price"), "expected price", True) if request.form.get("expected_price") else None
        minimum = as_decimal(request.form.get("minimum_price"), "minimum price", True) if request.form.get("minimum_price") else None
        if expected is not None and minimum is not None and minimum > expected:
            return "Minimum price cannot exceed expected price.", 400
        image_path = save_product_image(request.files.get("image"))
        with connection.cursor() as c:
            c.execute("""INSERT INTO products
                (farmer_id,crop_name,description,quantity,unit,quality,harvest_date,
                 expected_price,minimum_price,image_path,status)
                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active')""",
                (session["user_id"],crop,description or None,quantity,unit,quality or None,
                 request.form.get("harvest_date") or None,expected,minimum,image_path))
        connection.commit()
        flash("Product listed successfully.", "success")
        return redirect(url_for("farmer_products"))
    except ValueError as e:
        connection.rollback()
        return str(e), 400
    except Exception as e:
        connection.rollback()
        app.logger.exception("Add product failed")
        return f"Unable to add product: {e}", 500
    finally: connection.close()

@app.route("/farmer/my-products")
@role_required("farmer")
def farmer_products():
    connection = db_or_error()
    if connection is None: return "Database connection failed", 500
    try:
        with connection.cursor() as c:
            c.execute("SELECT * FROM products WHERE farmer_id=%s ORDER BY created_at DESC", (session["user_id"],))
            products = c.fetchall()
        return render_template("farmer/my_products.html", products=products)
    finally: connection.close()

@app.route("/farmer/edit-product/<int:product_id>", methods=["GET","POST"])
@role_required("farmer")
def edit_product(product_id):
    connection = db_or_error()
    if connection is None: return "Database connection failed", 500
    try:
        with connection.cursor() as c:
            c.execute("SELECT * FROM products WHERE product_id=%s AND farmer_id=%s",
                      (product_id,session["user_id"]))
            product = c.fetchone()
            if not product: return "Product not found",404
            if request.method == "GET":
                return render_template("farmer/edit_product.html", product=product)
            crop=request.form.get("crop_name","").strip()
            quantity=as_decimal(request.form.get("quantity"),"quantity")
            unit=request.form.get("unit","").strip()
            expected=as_decimal(request.form.get("expected_price"),"expected price",True) if request.form.get("expected_price") else None
            minimum=as_decimal(request.form.get("minimum_price"),"minimum price",True) if request.form.get("minimum_price") else None
            if not crop or not unit: return "Crop name and unit are required.",400
            if expected is not None and minimum is not None and minimum>expected: return "Minimum price cannot exceed expected price.",400
            image_path=product["image_path"]
            new_image=save_product_image(request.files.get("image"))
            if new_image: image_path=new_image
            c.execute("""UPDATE products SET crop_name=%s,description=%s,quantity=%s,unit=%s,
                         quality=%s,harvest_date=%s,expected_price=%s,minimum_price=%s,image_path=%s
                         WHERE product_id=%s AND farmer_id=%s""",
                      (crop,request.form.get("description","").strip() or None,quantity,unit,
                       request.form.get("quality","").strip() or None,request.form.get("harvest_date") or None,
                       expected,minimum,image_path,product_id,session["user_id"]))
        connection.commit()
        flash("Product updated.", "success")
        return redirect(url_for("farmer_products"))
    except ValueError as e:
        connection.rollback(); return str(e),400
    except Exception as e:
        connection.rollback(); app.logger.exception("Edit product failed"); return f"Unable to update product: {e}",500
    finally: connection.close()

@app.route("/farmer/delete-product/<int:product_id>", methods=["POST"])
@role_required("farmer")
def delete_product(product_id):
    connection=db_or_error()
    if connection is None: return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("DELETE FROM products WHERE product_id=%s AND farmer_id=%s",(product_id,session["user_id"]))
            if c.rowcount==0: return "Product not found.",404
        connection.commit()
        return redirect(url_for("farmer_products"))
    except Exception as e:
        connection.rollback(); app.logger.exception("Delete product failed"); return "Unable to delete product.",500
    finally: connection.close()

@app.route("/farmer/bids")
@role_required("farmer")
def farmer_bids():
    connection=db_or_error()
    if connection is None: return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT b.*,p.crop_name,p.unit,u.name AS buyer_name,u.phone AS buyer_phone
                         FROM bids b JOIN products p ON p.product_id=b.product_id
                         JOIN users u ON u.user_id=b.buyer_id
                         WHERE p.farmer_id=%s ORDER BY b.created_at DESC""",(session["user_id"],))
            bids=c.fetchall()
        return render_template("farmer/bids.html",bids=bids)
    finally: connection.close()

@app.route("/farmer/bid/<int:bid_id>/<action>", methods=["POST"])
@role_required("farmer")
def manage_bid(bid_id, action):
    if action not in ("accept","reject"): return "Invalid action",400
    connection=db_or_error()
    if connection is None: return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT b.*,p.farmer_id,p.quantity AS available_quantity,p.status AS product_status
                         FROM bids b JOIN products p ON p.product_id=b.product_id
                         WHERE b.bid_id=%s FOR UPDATE""",(bid_id,))
            bid=c.fetchone()
            if not bid or bid["farmer_id"]!=session["user_id"]: return "Bid not found.",404
            if bid["status"]!="pending": return "This bid has already been processed.",400
            if action=="reject":
                c.execute("UPDATE bids SET status='rejected' WHERE bid_id=%s",(bid_id,))
            else:
                if bid["product_status"]!="active": return "This product is no longer available.",400
                if Decimal(str(bid["quantity"]))>Decimal(str(bid["available_quantity"])):
                    return "Bid quantity exceeds available product quantity.",400
                total=Decimal(str(bid["bid_amount"]))*Decimal(str(bid["quantity"]))
                c.execute("UPDATE bids SET status='accepted' WHERE bid_id=%s",(bid_id,))
                c.execute("""INSERT INTO transactions(product_id,bid_id,farmer_id,buyer_id,total_amount,status)
                             VALUES(%s,%s,%s,%s,%s,'pending')""",
                          (bid["product_id"],bid_id,session["user_id"],bid["buyer_id"],total))
                remaining=Decimal(str(bid["available_quantity"]))-Decimal(str(bid["quantity"]))
                new_status="sold" if remaining<=0 else "active"
                c.execute("UPDATE products SET quantity=%s,status=%s WHERE product_id=%s",
                          (max(remaining,Decimal("0")),new_status,bid["product_id"]))
                c.execute("INSERT INTO notifications(user_id,message) VALUES(%s,%s)",
                          (bid["buyer_id"],f"Your bid for {bid['quantity']} units was accepted. Complete payment from My Transactions."))
        connection.commit()
        flash(f"Bid {action}ed successfully.", "success")
        return redirect(url_for("farmer_bids"))
    except Exception as e:
        connection.rollback(); app.logger.exception("Bid management failed"); return f"Unable to process bid: {e}",500
    finally: connection.close()

@app.route("/farmer/transactions")
@role_required("farmer")
def farmer_transactions():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT t.*,p.crop_name,u.name AS buyer_name FROM transactions t
                         JOIN products p ON p.product_id=t.product_id JOIN users u ON u.user_id=t.buyer_id
                         WHERE t.farmer_id=%s ORDER BY t.transaction_date DESC""",(session["user_id"],))
            rows=c.fetchall()
        return render_template("farmer/transactions.html",transactions=rows)
    finally:connection.close()

@app.route("/farmer/rewards")
@role_required("farmer")
def farmer_rewards():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT points FROM rewards WHERE farmer_id=%s",(session["user_id"],))
            reward=c.fetchone() or {"points":0}
            c.execute("""SELECT * FROM reward_redemptions WHERE farmer_id=%s ORDER BY created_at DESC""",(session["user_id"],))
            history=c.fetchall()
        return render_template("farmer/rewards.html",reward=reward,history=history)
    finally:connection.close()

# ---------------- BUYER ----------------
@app.route("/buyer/dashboard")
@role_required("buyer")
def buyer_dashboard():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT COUNT(*) AS n FROM bids WHERE buyer_id=%s",(session["user_id"],)); bid_count=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM transactions WHERE buyer_id=%s",(session["user_id"],)); tx_count=c.fetchone()["n"]
            c.execute("SELECT balance FROM wallets WHERE buyer_id=%s",(session["user_id"],)); wallet=c.fetchone() or {"balance":0}
        return render_template("buyer/dashboard.html",bid_count=bid_count,tx_count=tx_count,wallet=wallet)
    finally:connection.close()

@app.route("/buyer/products")
@role_required("buyer")
def buyer_products():
    search=request.args.get("search","").strip()
    crop=request.args.get("crop","").strip()
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT DISTINCT crop_name FROM products WHERE status='active' ORDER BY crop_name")
            crop_names=c.fetchall()
            query="""SELECT p.*,u.name AS farmer_name FROM products p JOIN users u ON u.user_id=p.farmer_id
                     WHERE p.status='active' AND p.quantity>0"""
            params=[]
            if search: query+=" AND p.crop_name LIKE %s";params.append(f"%{search}%")
            if crop: query+=" AND p.crop_name=%s";params.append(crop)
            query+=" ORDER BY p.created_at DESC"
            c.execute(query,tuple(params)); products=c.fetchall()
        return render_template("buyer/products.html",products=products,crop_names=crop_names,search=search,selected_crop=crop)
    finally:connection.close()

@app.route("/buyer/product/<int:product_id>")
@role_required("buyer")
def buyer_product_details(product_id):
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT p.*,u.name AS farmer_name FROM products p JOIN users u ON u.user_id=p.farmer_id
                         WHERE p.product_id=%s""",(product_id,))
            product=c.fetchone()
        if not product:return "Product not found",404
        return render_template("buyer/product_details.html",product=product)
    finally:connection.close()

@app.route("/buyer/place-bid/<int:product_id>",methods=["POST"])
@role_required("buyer")
def place_bid(product_id):
    try:
        amount=as_decimal(request.form.get("bid_amount"),"bid amount")
        quantity=as_decimal(request.form.get("quantity"),"quantity")
    except ValueError as e:return str(e),400
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT quantity,status,farmer_id FROM products WHERE product_id=%s FOR UPDATE",(product_id,))
            product=c.fetchone()
            if not product:return "Product not found",404
            if product["status"]!="active":return "Product is not available for bidding.",400
            if product["farmer_id"]==session["user_id"]:return "You cannot bid on your own product.",400
            if quantity>Decimal(str(product["quantity"])):return "Bid quantity exceeds available quantity.",400
            c.execute("""INSERT INTO bids(product_id,buyer_id,bid_amount,quantity,status)
                         VALUES(%s,%s,%s,%s,'pending')""",(product_id,session["user_id"],amount,quantity))
            c.execute("INSERT INTO notifications(user_id,message) VALUES(%s,%s)",
                      (product["farmer_id"],f"New bid received for product #{product_id}."))
        connection.commit()
        flash("Your bid was submitted.", "success")
        return redirect(url_for("buyer_my_bids"))
    except Exception as e:
        connection.rollback();app.logger.exception("Bid submission failed");return f"Bid submission failed: {e}",500
    finally:connection.close()

@app.route("/buyer/my-bids")
@role_required("buyer")
def buyer_my_bids():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT b.*,p.crop_name,p.unit,u.name AS farmer_name
                         FROM bids b JOIN products p ON p.product_id=b.product_id
                         JOIN users u ON u.user_id=p.farmer_id
                         WHERE b.buyer_id=%s ORDER BY b.created_at DESC""",(session["user_id"],))
            bids=c.fetchall()
        return render_template("buyer/my_bids.html",bids=bids)
    finally:connection.close()

@app.route("/buyer/wallet",methods=["GET","POST"])
@role_required("buyer")
def buyer_wallet():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        if request.method=="POST":
            amount=as_decimal(request.form.get("amount"),"top-up amount")
            if amount>Decimal("100000"):return "Demo top-up limit is ₹100,000.",400
            with connection.cursor() as c:
                c.execute("INSERT IGNORE INTO wallets(buyer_id,balance) VALUES(%s,0)",(session["user_id"],))
                c.execute("UPDATE wallets SET balance=balance+%s WHERE buyer_id=%s",(amount,session["user_id"]))
                c.execute("""INSERT INTO wallet_transactions(buyer_id,transaction_type,amount,description)
                             VALUES(%s,'credit',%s,'Demo wallet top-up')""",(session["user_id"],amount))
            connection.commit()
            flash("Demo wallet credited. No real payment was processed.","success")
            return redirect(url_for("buyer_wallet"))
        with connection.cursor() as c:
            c.execute("SELECT balance FROM wallets WHERE buyer_id=%s",(session["user_id"],));wallet=c.fetchone() or {"balance":0}
            c.execute("SELECT * FROM wallet_transactions WHERE buyer_id=%s ORDER BY created_at DESC",(session["user_id"],));history=c.fetchall()
        return render_template("buyer/wallet.html",wallet=wallet,history=history)
    except ValueError as e:
        connection.rollback();return str(e),400
    except Exception as e:
        connection.rollback();app.logger.exception("Wallet failed");return f"Wallet error: {e}",500
    finally:connection.close()

@app.route("/buyer/transactions")
@role_required("buyer")
def buyer_transactions():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT t.*,p.crop_name,u.name AS farmer_name FROM transactions t
                         JOIN products p ON p.product_id=t.product_id JOIN users u ON u.user_id=t.farmer_id
                         WHERE t.buyer_id=%s ORDER BY t.transaction_date DESC""",(session["user_id"],))
            rows=c.fetchall()
        return render_template("buyer/transactions.html",transactions=rows)
    finally:connection.close()

@app.route("/buyer/transaction/<int:transaction_id>/pay",methods=["POST"])
@role_required("buyer")
def pay_transaction(transaction_id):
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT * FROM transactions WHERE transaction_id=%s AND buyer_id=%s FOR UPDATE",
                      (transaction_id,session["user_id"]))
            tx=c.fetchone()
            if not tx:return "Transaction not found.",404
            if tx["status"]!="pending":return "This transaction is not pending.",400
            c.execute("SELECT balance FROM wallets WHERE buyer_id=%s FOR UPDATE",(session["user_id"],))
            wallet=c.fetchone()
            if not wallet or Decimal(str(wallet["balance"]))<Decimal(str(tx["total_amount"])):
                return "Insufficient wallet balance. Add demo funds to your wallet first.",400
            c.execute("UPDATE wallets SET balance=balance-%s WHERE buyer_id=%s",(tx["total_amount"],session["user_id"]))
            c.execute("""INSERT INTO wallet_transactions(buyer_id,transaction_type,amount,description)
                         VALUES(%s,'debit',%s,%s)""",(session["user_id"],tx["total_amount"],f"Payment for transaction #{transaction_id}"))
            c.execute("UPDATE transactions SET status='completed' WHERE transaction_id=%s",(transaction_id,))
            c.execute("UPDATE products SET status='sold' WHERE product_id=%s AND quantity<=0",(tx["product_id"],))
            c.execute("INSERT INTO rewards(farmer_id,points) VALUES(%s,0) ON DUPLICATE KEY UPDATE points=points+%s",
                      (tx["farmer_id"],max(1,int(Decimal(str(tx["total_amount"]))/Decimal("100")))))
            c.execute("INSERT INTO notifications(user_id,message) VALUES(%s,%s)",
                      (tx["farmer_id"],f"Payment completed for transaction #{transaction_id}."))
        connection.commit()
        flash("Payment completed using demo wallet.", "success")
        return redirect(url_for("buyer_transactions"))
    except Exception as e:
        connection.rollback();app.logger.exception("Payment failed");return f"Payment failed: {e}",500
    finally:connection.close()

# ---------------- EQUIPMENT MARKETPLACE ----------------
@app.route("/buyer/equipment")
@role_required("buyer")
def equipment_marketplace():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT * FROM equipment WHERE stock>0 ORDER BY product_name")
            items=c.fetchall()
        return render_template("buyer/equipment.html",equipment=items)
    finally:connection.close()

@app.route("/buyer/equipment/<int:equipment_id>/order",methods=["POST"])
@role_required("buyer")
def order_equipment(equipment_id):
    try: quantity=int(request.form.get("quantity","1"))
    except ValueError:return "Invalid quantity.",400
    if quantity<1:return "Quantity must be at least 1.",400
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT * FROM equipment WHERE equipment_id=%s FOR UPDATE",(equipment_id,))
            item=c.fetchone()
            if not item:return "Equipment not found.",404
            if quantity>item["stock"]:return "Requested quantity exceeds stock.",400
            total=Decimal(str(item["price"]))*quantity*(Decimal("1")-Decimal(str(item["discount_percent"] or 0))/100)
            c.execute("""INSERT INTO equipment_orders(buyer_id,equipment_id,quantity,total_amount,status)
                         VALUES(%s,%s,%s,%s,'pending')""",(session["user_id"],equipment_id,quantity,total))
            c.execute("UPDATE equipment SET stock=stock-%s WHERE equipment_id=%s",(quantity,equipment_id))
        connection.commit()
        flash("Equipment order placed (payment is not processed).","success")
        return redirect(url_for("equipment_marketplace"))
    except Exception as e:
        connection.rollback();app.logger.exception("Equipment order failed");return f"Order failed: {e}",500
    finally:connection.close()

# ---------------- MARKET DATA / AI HELPER ----------------

@app.route("/market/prices")
@role_required("farmer", "buyer")
def market_prices():

    crop = request.args.get("crop", "").strip()
    location = request.args.get("location", "").strip() or None

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed", 500

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT DISTINCT crop_name
                FROM market_prices
                WHERE crop_name IS NOT NULL
                  AND crop_name != ''
                ORDER BY crop_name
            """)

            crop_names = cursor.fetchall()

        prices = get_market_prices(crop, location) if crop else []

        return render_template(
            "market/prices.html",
            crop=crop,
            location=location,
            prices=prices,
            crop_names=crop_names
        )

    finally:
        connection.close()

@app.route("/api/assistant",methods=["POST"])
@role_required("farmer","buyer")
def assistant_api():
    data=request.get_json(silent=True) or {}
    question=(data.get("message") or "").strip()
    if not question:return jsonify(reply="Please enter a question.")
    import re
    match=re.search(r"(?:price|rate|market)\s+(?:of\s+)?([a-zA-Z ]+)",question,re.I)
    if match:
        crop=match.group(1).strip().split(" in ")[0].strip()
        prices=get_market_prices(crop)
        if prices:
            latest=prices[:5]
            summary="; ".join(f"{p['market_name']} ({p['location']}): modal ₹{p['modal_price']}" for p in latest)
            return jsonify(reply=f"Available market price records for {crop}: {summary}. Check the date and local market before making a sale decision.")
    return jsonify(reply="I can help with marketplace navigation and general farming information. Ask me about a crop's market price, bid status, crop quality, irrigation basics or fertilizer guidance. For pesticide or disease treatment, verify advice with a local agricultural officer before applying chemicals.")

@app.route("/farmer/manage-bids")
def farmer_manage_bids():

    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    if session.get("role") != "farmer":
        return "Access Denied", 403

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed", 500

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    b.bid_id,
                    b.product_id,
                    b.bid_amount,
                    b.quantity,
                    b.status,
                    b.created_at,
                    p.crop_name,
                    u.name AS buyer_name
                FROM bids b
                JOIN products p
                    ON b.product_id = p.product_id
                JOIN users u
                    ON b.buyer_id = u.user_id
                WHERE p.farmer_id = %s
                ORDER BY b.created_at DESC
            """, (session["user_id"],))

            bids = cursor.fetchall()

        return render_template(
            "farmer/manage_bids.html",
            bids=bids
        )

    except Exception as error:
        print("FARMER BIDS ERROR:", error)
        return f"Error loading bids: {error}", 500

    finally:
        connection.close()


@app.route("/farmer/update-bid/<int:bid_id>/<action>",
           methods=["POST"])
def farmer_update_bid(bid_id, action):

    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    if session.get("role") != "farmer":
        return "Access Denied", 403

    if action not in ["accepted", "rejected"]:
        return "Invalid action", 400

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed", 500

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                UPDATE bids b
                JOIN products p
                    ON b.product_id = p.product_id
                SET b.status = %s
                WHERE b.bid_id = %s
                  AND p.farmer_id = %s
                  AND b.status = 'pending'
            """, (
                action,
                bid_id,
                session["user_id"]
            ))

            updated = cursor.rowcount

        connection.commit()

        if updated == 0:
            return "Bid not found or already processed.", 404

        return redirect(url_for("farmer_manage_bids"))

    except Exception as error:
        connection.rollback()
        print("UPDATE BID ERROR:", error)
        return f"Bid update failed: {error}", 500

    finally:
        connection.close()

# ---------------- ADMIN ----------------
@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT COUNT(*) AS n FROM users WHERE role='farmer'");farmers=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM users WHERE role='buyer'");buyers=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM products");products=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM bids");bids=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM transactions");transactions=c.fetchone()["n"]
            c.execute("SELECT COUNT(*) AS n FROM transactions WHERE status='pending'");pending_transactions=c.fetchone()["n"]
            c.execute("SELECT COALESCE(SUM(total_amount),0) AS n FROM transactions WHERE status='completed'");revenue=c.fetchone()["n"]
            c.execute("""SELECT t.transaction_id,p.crop_name,uf.name AS farmer_name,
                         ub.name AS buyer_name,t.total_amount,t.status,t.transaction_date
                         FROM transactions t JOIN products p ON p.product_id=t.product_id
                         JOIN users uf ON uf.user_id=t.farmer_id
                         JOIN users ub ON ub.user_id=t.buyer_id
                         ORDER BY t.transaction_date DESC LIMIT 8""")
            recent_transactions=c.fetchall()
        return render_template("admin/dashboard.html",farmers=farmers,buyers=buyers,
            products=products,bids=bids,transactions=transactions,
            pending_transactions=pending_transactions,revenue=revenue,
            recent_transactions=recent_transactions)
    finally:connection.close()

@app.route("/admin/farmers")
@role_required("admin")
def admin_farmers():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT user_id,name,email,phone,created_at FROM users WHERE role='farmer' ORDER BY created_at DESC")
            rows=c.fetchall()
        return render_template("admin/farmers.html",rows=rows)
    finally:connection.close()

@app.route("/admin/buyers")
@role_required("admin")
def admin_buyers():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT user_id,name,email,phone,created_at FROM users WHERE role='buyer' ORDER BY created_at DESC")
            rows=c.fetchall()
        return render_template("admin/buyers.html",rows=rows)
    finally:connection.close()

@app.route("/admin/products")
@role_required("admin")
def admin_products():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("SELECT p.*,u.name AS farmer_name FROM products p JOIN users u ON u.user_id=p.farmer_id ORDER BY p.created_at DESC")
            rows=c.fetchall()
        return render_template("admin/products.html",rows=rows)
    finally:connection.close()

@app.route("/admin/transactions")
@role_required("admin")
def admin_transactions():
    connection=db_or_error()
    if connection is None:return "Database connection failed",500
    try:
        with connection.cursor() as c:
            c.execute("""SELECT t.transaction_id,p.crop_name,uf.name AS farmer_name,
                         ub.name AS buyer_name,t.total_amount,t.status,t.transaction_date
                         FROM transactions t JOIN products p ON p.product_id=t.product_id
                         JOIN users uf ON uf.user_id=t.farmer_id
                         JOIN users ub ON ub.user_id=t.buyer_id
                         ORDER BY t.transaction_date DESC""")
            rows=c.fetchall()
        return render_template("admin/transactions.html",rows=rows)
    finally:connection.close()

@app.route("/check-routes")
@role_required("admin")
def check_routes():
    return "<br>".join(str(rule) for rule in app.url_map.iter_rules())

if __name__=="__main__":
    app.run(debug=True)
