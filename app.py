"""ShopZone - E-commerce web app (Flask + SQLite)
Run:  pip install flask   ->   python app.py   ->   http://127.0.0.1:5000
Admin login: admin@shop.com / admin123
"""
import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "shop.db")
STATUSES = ["Pending", "Processing", "Shipped", "Delivered", "Cancelled"]

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
    phone TEXT DEFAULT '', address TEXT DEFAULT '',
    is_admin INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS products(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, category TEXT NOT NULL, description TEXT DEFAULT '',
    price REAL NOT NULL, stock INTEGER NOT NULL DEFAULT 0, emoji TEXT DEFAULT '📦');
CREATE TABLE IF NOT EXISTS orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL, total REAL NOT NULL, status TEXT NOT NULL,
    name TEXT, phone TEXT, address TEXT, payment TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS order_items(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL, product_id INTEGER, name TEXT, emoji TEXT,
    price REAL, qty INTEGER);
"""

SEED = [
    ("Wireless Earbuds", "Electronics", "Bluetooth 5.3, 24 hour battery with charging case.", 4999, 25, "🎧"),
    ("Smart Watch", "Electronics", "Heart-rate, sleep tracking and 7 day battery.", 8999, 15, "⌚"),
    ("Power Bank 20000mAh", "Electronics", "Fast charging, dual USB output.", 3499, 40, "🔋"),
    ("Mechanical Keyboard", "Electronics", "Hot-swappable switches with RGB backlight.", 6500, 12, "⌨️"),
    ("Cotton Kurta", "Fashion", "Soft summer cotton, available in all sizes.", 2799, 30, "👕"),
    ("Running Shoes", "Fashion", "Lightweight mesh with cushioned sole.", 5999, 20, "👟"),
    ("Leather Wallet", "Fashion", "Genuine leather, 6 card slots.", 1499, 50, "👛"),
    ("Sunglasses", "Fashion", "UV400 protection, polarized lenses.", 1999, 35, "🕶️"),
    ("Ceramic Mug Set", "Home", "Set of 4 hand-glazed mugs.", 1899, 28, "☕"),
    ("Desk Lamp", "Home", "Adjustable LED lamp with 3 colour modes.", 2599, 18, "💡"),
    ("Non-stick Frying Pan", "Home", "28cm pan with heat-proof handle.", 2299, 22, "🍳"),
    ("Yoga Mat", "Sports", "6mm anti-slip mat with carry strap.", 1799, 45, "🧘"),
    ("Football", "Sports", "Size 5 stitched match ball.", 1299, 60, "⚽"),
    ("Water Bottle 1L", "Sports", "Insulated steel, keeps cold for 24 hours.", 1599, 5, "🧴"),
    ("Novel Collection", "Books", "Bundle of 3 bestselling novels.", 2400, 0, "📚"),
]


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO products(name,category,description,price,stock,emoji) VALUES(?,?,?,?,?,?)", SEED)
    if db.execute("SELECT COUNT(*) FROM users WHERE is_admin=1").fetchone()[0] == 0:
        db.execute("INSERT INTO users(name,email,password,is_admin,created_at) VALUES(?,?,?,1,?)",
                   ("Admin", "admin@shop.com", generate_password_hash("admin123"), now()))
    db.commit()
    db.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- helpers
@app.template_filter("pkr")
def pkr(v):
    return "Rs {:,.0f}".format(v or 0)


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not session.get("user_id"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrapper


def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*a, **kw):
        u = current_user()
        if not u or not u["is_admin"]:
            abort(403)
        return f(*a, **kw)
    return wrapper


def cart_details():
    """Return (items, total) from the session cart."""
    cart = session.get("cart", {})
    items, total = [], 0
    for pid, qty in cart.items():
        p = get_db().execute("SELECT * FROM products WHERE id=?", (int(pid),)).fetchone()
        if p is None:
            continue
        qty = min(qty, p["stock"]) if p["stock"] else 0
        sub = p["price"] * qty
        items.append({"p": p, "qty": qty, "sub": sub})
        total += sub
    return items, total


@app.context_processor
def inject():
    return {"me": current_user(),
            "cart_count": sum(session.get("cart", {}).values()),
            "STATUSES": STATUSES}


# ---------------------------------------------------------------- shop
@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    sort = request.args.get("sort", "new")
    sql, args = "SELECT * FROM products WHERE 1=1", []
    if q:
        sql += " AND (name LIKE ? OR description LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    if cat:
        sql += " AND category=?"
        args.append(cat)
    sql += {"low": " ORDER BY price ASC", "high": " ORDER BY price DESC",
            "name": " ORDER BY name ASC"}.get(sort, " ORDER BY id DESC")
    db = get_db()
    products = db.execute(sql, args).fetchall()
    cats = [r[0] for r in db.execute("SELECT DISTINCT category FROM products ORDER BY 1")]
    return render_template("index.html", products=products, cats=cats, q=q, cat=cat, sort=sort)


@app.route("/product/<int:pid>")
def product(pid):
    p = get_db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    related = get_db().execute(
        "SELECT * FROM products WHERE category=? AND id!=? LIMIT 4", (p["category"], pid)).fetchall()
    return render_template("product.html", p=p, related=related)


# ---------------------------------------------------------------- cart
@app.route("/cart")
def cart():
    items, total = cart_details()
    return render_template("cart.html", items=items, total=total)


@app.route("/cart/add/<int:pid>", methods=["POST"])
def cart_add(pid):
    p = get_db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    wants_json = request.headers.get("X-Requested-With") == "fetch"
    if not p:
        abort(404)
    qty = max(1, int(request.form.get("qty", 1) or 1))
    cart = session.get("cart", {})
    have = cart.get(str(pid), 0)
    ok, msg = True, f"{p['name']} added to cart."
    if p["stock"] <= 0:
        ok, msg = False, "This product is out of stock."
    elif have + qty > p["stock"]:
        cart[str(pid)] = p["stock"]
        msg = f"Only {p['stock']} in stock. Cart updated to the maximum."
    else:
        cart[str(pid)] = have + qty
    session["cart"] = cart
    if wants_json:
        return jsonify(ok=ok, message=msg, count=sum(cart.values()))
    flash(msg, "success" if ok else "error")
    return redirect(request.referrer or url_for("cart"))


@app.route("/cart/update/<int:pid>", methods=["POST"])
def cart_update(pid):
    cart = session.get("cart", {})
    p = get_db().execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()
    qty = int(request.form.get("qty", 1) or 0)
    if qty <= 0 or not p:
        cart.pop(str(pid), None)
    else:
        cart[str(pid)] = min(qty, p["stock"])
    session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/cart/remove/<int:pid>", methods=["POST"])
def cart_remove(pid):
    cart = session.get("cart", {})
    cart.pop(str(pid), None)
    session["cart"] = cart
    flash("Item removed from cart.", "info")
    return redirect(url_for("cart"))


# ---------------------------------------------------------------- checkout & orders
@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    items, total = cart_details()
    items = [i for i in items if i["qty"] > 0]
    if not items:
        flash("Your cart is empty.", "info")
        return redirect(url_for("index"))
    user = current_user()
    shipping = 0 if total >= 5000 else 250
    if request.method == "POST":
        name = request.form["name"].strip()
        phone = request.form["phone"].strip()
        address = request.form["address"].strip()
        payment = request.form.get("payment", "Cash on Delivery")
        if not (name and phone and address):
            flash("Please fill in name, phone and address.", "error")
            return render_template("checkout.html", items=items, total=total, shipping=shipping, user=user)
        db = get_db()
        for i in items:  # re-check stock
            fresh = db.execute("SELECT stock FROM products WHERE id=?", (i["p"]["id"],)).fetchone()
            if fresh["stock"] < i["qty"]:
                flash(f"Sorry, {i['p']['name']} no longer has enough stock.", "error")
                return redirect(url_for("cart"))
        cur = db.execute(
            "INSERT INTO orders(user_id,total,status,name,phone,address,payment,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (user["id"], total + shipping, "Pending", name, phone, address, payment, now()))
        oid = cur.lastrowid
        for i in items:
            p = i["p"]
            db.execute("INSERT INTO order_items(order_id,product_id,name,emoji,price,qty) VALUES(?,?,?,?,?,?)",
                       (oid, p["id"], p["name"], p["emoji"], p["price"], i["qty"]))
            db.execute("UPDATE products SET stock=stock-? WHERE id=?", (i["qty"], p["id"]))
        db.execute("UPDATE users SET phone=?, address=? WHERE id=? AND (phone='' OR address='')",
                   (phone, address, user["id"]))
        db.commit()
        session["cart"] = {}
        flash(f"Order #{oid} placed successfully!", "success")
        return redirect(url_for("order_detail", oid=oid))
    return render_template("checkout.html", items=items, total=total, shipping=shipping, user=user)


@app.route("/orders")
@login_required
def orders():
    rows = get_db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",
                            (session["user_id"],)).fetchall()
    return render_template("orders.html", orders=rows)


def load_order(oid):
    db = get_db()
    o = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o:
        abort(404)
    u = current_user()
    if o["user_id"] != u["id"] and not u["is_admin"]:
        abort(403)
    items = db.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall()
    return o, items


@app.route("/orders/<int:oid>")
@login_required
def order_detail(oid):
    o, items = load_order(oid)
    return render_template("order_detail.html", o=o, items=items)


@app.route("/orders/<int:oid>/cancel", methods=["POST"])
@login_required
def order_cancel(oid):
    o, items = load_order(oid)
    if o["status"] != "Pending":
        flash("Only pending orders can be cancelled.", "error")
    else:
        db = get_db()
        for i in items:
            db.execute("UPDATE products SET stock=stock+? WHERE id=?", (i["qty"], i["product_id"]))
        db.execute("UPDATE orders SET status='Cancelled' WHERE id=?", (oid,))
        db.commit()
        flash("Order cancelled and stock restored.", "success")
    return redirect(url_for("order_detail", oid=oid))


# ---------------------------------------------------------------- dashboard
@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    db = get_db()
    uid = session["user_id"]
    if request.method == "POST":
        db.execute("UPDATE users SET name=?, phone=?, address=? WHERE id=?",
                   (request.form["name"].strip(), request.form["phone"].strip(),
                    request.form["address"].strip(), uid))
        db.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("dashboard"))
    stats = db.execute(
        """SELECT COUNT(*) AS n,
                  COALESCE(SUM(CASE WHEN status!='Cancelled' THEN total END),0) AS spent,
                  COALESCE(SUM(CASE WHEN status IN ('Pending','Processing','Shipped') THEN 1 END),0) AS active,
                  COALESCE(SUM(CASE WHEN status='Delivered' THEN 1 END),0) AS delivered
           FROM orders WHERE user_id=?""", (uid,)).fetchone()
    recent = db.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    top = db.execute(
        """SELECT oi.name, oi.emoji, SUM(oi.qty) AS q FROM order_items oi
           JOIN orders o ON o.id=oi.order_id WHERE o.user_id=? AND o.status!='Cancelled'
           GROUP BY oi.name ORDER BY q DESC LIMIT 3""", (uid,)).fetchall()
    return render_template("dashboard.html", stats=stats, recent=recent, top=top)


# ---------------------------------------------------------------- auth
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        pw = request.form["password"]
        if not name or "@" not in email or len(pw) < 6:
            flash("Enter a name, a valid email and a password of at least 6 characters.", "error")
        elif get_db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            flash("An account with this email already exists.", "error")
        else:
            db = get_db()
            cur = db.execute("INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)",
                             (name, email, generate_password_hash(pw), now()))
            db.commit()
            session["user_id"] = cur.lastrowid
            flash("Welcome to ShopZone!", "success")
            return redirect(url_for("index"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        u = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u and check_password_hash(u["password"], request.form["password"]):
            cart = session.get("cart", {})
            session.clear()
            session["user_id"] = u["id"]
            session["cart"] = cart
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("index"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------- admin
@app.route("/admin")
@admin_required
def admin_home():
    db = get_db()
    s = {
        "products": db.execute("SELECT COUNT(*) FROM products").fetchone()[0],
        "low": db.execute("SELECT COUNT(*) FROM products WHERE stock<=5").fetchone()[0],
        "orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "pending": db.execute("SELECT COUNT(*) FROM orders WHERE status='Pending'").fetchone()[0],
        "revenue": db.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE status!='Cancelled'").fetchone()[0],
        "customers": db.execute("SELECT COUNT(*) FROM users WHERE is_admin=0").fetchone()[0],
    }
    recent = db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 6").fetchall()
    return render_template("admin_home.html", s=s, recent=recent)


@app.route("/admin/products")
@admin_required
def admin_products():
    rows = get_db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("admin_products.html", products=rows)


@app.route("/admin/products/new", methods=["GET", "POST"])
@app.route("/admin/products/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def admin_product_form(pid=None):
    db = get_db()
    p = db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone() if pid else None
    if pid and not p:
        abort(404)
    if request.method == "POST":
        f = request.form
        try:
            vals = (f["name"].strip(), f["category"].strip(), f["description"].strip(),
                    float(f["price"]), int(f["stock"]), f.get("emoji", "").strip() or "📦")
        except ValueError:
            flash("Price and stock must be numbers.", "error")
            return render_template("admin_product_form.html", p=p)
        if pid:
            db.execute("UPDATE products SET name=?,category=?,description=?,price=?,stock=?,emoji=? WHERE id=?",
                       vals + (pid,))
            flash("Product updated.", "success")
        else:
            db.execute("INSERT INTO products(name,category,description,price,stock,emoji) VALUES(?,?,?,?,?,?)", vals)
            flash("Product added.", "success")
        db.commit()
        return redirect(url_for("admin_products"))
    return render_template("admin_product_form.html", p=p)


@app.route("/admin/products/<int:pid>/delete", methods=["POST"])
@admin_required
def admin_product_delete(pid):
    db = get_db()
    db.execute("DELETE FROM products WHERE id=?", (pid,))
    db.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("admin_products"))


@app.route("/admin/orders")
@admin_required
def admin_orders():
    status = request.args.get("status", "")
    sql = "SELECT * FROM orders" + (" WHERE status=?" if status else "") + " ORDER BY id DESC"
    rows = get_db().execute(sql, (status,) if status else ()).fetchall()
    return render_template("admin_orders.html", orders=rows, status=status)


@app.route("/admin/orders/<int:oid>/status", methods=["POST"])
@admin_required
def admin_order_status(oid):
    new = request.form.get("status")
    db = get_db()
    o = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o or new not in STATUSES:
        abort(400)
    if new == "Cancelled" and o["status"] != "Cancelled":  # restock
        for i in db.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)):
            db.execute("UPDATE products SET stock=stock+? WHERE id=?", (i["qty"], i["product_id"]))
    db.execute("UPDATE orders SET status=? WHERE id=?", (new, oid))
    db.commit()
    flash(f"Order #{oid} marked as {new}.", "success")
    return redirect(request.referrer or url_for("admin_orders"))


@app.errorhandler(403)
def e403(_):
    return render_template("error.html", code=403, msg="You do not have access to this page."), 403


@app.errorhandler(404)
def e404(_):
    return render_template("error.html", code=404, msg="We could not find that page."), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True)
