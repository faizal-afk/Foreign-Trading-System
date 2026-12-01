import os, sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY","replace-this-secret-key")
DB=os.path.join(os.path.dirname(__file__),"trading.db")
SAMPLE=[
("Japan","Wireless Earbuds","Electronics","Bluetooth audio earbuds with charging case",2499,"audio bluetooth wireless"),
("Japan","Digital Camera","Electronics","Compact camera for travel photography",18999,"camera photography travel"),
("South Korea","Smart Watch","Electronics","Fitness tracking smartwatch",4999,"watch fitness wearable"),
("Germany","Mechanical Keyboard","Electronics","Mechanical computer keyboard for gaming",3599,"keyboard computer gaming"),
("Italy","Leather Wallet","Fashion","Leather wallet with card slots",1899,"wallet leather fashion"),
("France","Skincare Set","Beauty","Daily skincare and face care products",2799,"skincare beauty face care"),
("United Kingdom","Travel Backpack","Accessories","Durable backpack for travel",3199,"backpack travel bag"),
("United States","Running Shoes","Fashion","Lightweight running shoes for exercise",5499,"shoes running sports"),
("China","Desk Lamp","Home","LED desk lamp with adjustable brightness",1299,"lamp led lighting"),
("Switzerland","Wrist Watch","Fashion","Minimal stainless steel wrist watch",7999,"watch fashion accessory")]

def db():
    if "db" not in g:
        g.db=sqlite3.connect(DB); g.db.row_factory=sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(error):
    con=g.pop("db",None)
    if con: con.close()

def init_db():
    con=sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT,email TEXT UNIQUE,password_hash TEXT,role TEXT DEFAULT 'buyer');
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,country TEXT,name TEXT,category TEXT,description TEXT,price_inr REAL,tags TEXT);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user_id INTEGER,product_id INTEGER,quantity INTEGER,total_inr REAL,status TEXT,fraud_score INTEGER DEFAULT 0,fraud_reasons TEXT DEFAULT '',created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
    """)
    cols={r[1] for r in con.execute("PRAGMA table_info(orders)")}
    if "fraud_score" not in cols: con.execute("ALTER TABLE orders ADD COLUMN fraud_score INTEGER DEFAULT 0")
    if "fraud_reasons" not in cols: con.execute("ALTER TABLE orders ADD COLUMN fraud_reasons TEXT DEFAULT ''")
    if con.execute("SELECT COUNT(*) FROM products").fetchone()[0]==0:
        con.executemany("INSERT INTO products(country,name,category,description,price_inr,tags) VALUES(?,?,?,?,?,?)",SAMPLE)
    con.commit(); con.close()

def login_required(fn):
    @wraps(fn)
    def wrap(*a,**kw):
        if not session.get("uid"):
            flash("Please log in first.","warning"); return redirect(url_for("login"))
        return fn(*a,**kw)
    return wrap

def recommend(pid,limit=4):
    products=db().execute("SELECT * FROM products").fetchall()
    if len(products)<2:return []
    texts=[f"{p['name']} {p['category']} {p['description']} {p['tags']}" for p in products]
    matrix=TfidfVectorizer(stop_words="english").fit_transform(texts)
    sims=cosine_similarity(matrix,matrix)
    idx={p["id"]:i for i,p in enumerate(products)}.get(pid)
    if idx is None:return []
    ranked=sorted([(i,float(sims[idx][i])) for i in range(len(products)) if i!=idx],key=lambda x:x[1],reverse=True)
    return [dict(products[i],similarity=s) for i,s in ranked[:limit] if s>0]

def fraud_check(uid,qty,total):
    # Educational, explainable rules; NOT a trained ML fraud model.
    score=0; reasons=[]
    if total>=50000: score+=40; reasons.append("High transaction value (₹50,000+)")
    if qty>=6: score+=25; reasons.append("High quantity (6+ units)")
    if qty>=10: score+=15; reasons.append("Very high quantity (10+ units)")
    recent=db().execute("SELECT COUNT(*) FROM orders WHERE user_id=? AND datetime(created_at)>=datetime('now','-10 minutes')",(uid,)).fetchone()[0]
    if recent>=3: score+=30; reasons.append("Multiple recent orders in 10 minutes")
    score=min(score,100)
    status="Pending manual review" if score>=50 else "Order placed"
    return score,reasons,status

@app.route("/")
def home():
    q=request.args.get("q","").strip(); cat=request.args.get("category","").strip()
    sql="SELECT * FROM products WHERE 1=1"; args=[]
    if q:
        sql+=" AND (name LIKE ? OR country LIKE ? OR description LIKE ? OR tags LIKE ?)"
        args += [f"%{q}%"]*4
    if cat: sql+=" AND category=?"; args.append(cat)
    products=db().execute(sql+" ORDER BY name",args).fetchall()
    cats=[r[0] for r in db().execute("SELECT DISTINCT category FROM products ORDER BY category")]
    return render_template("home.html",products=products,categories=cats,q=q,cat=cat)

@app.route("/product/<int:pid>")
def product(pid):
    p=db().execute("SELECT * FROM products WHERE id=?",(pid,)).fetchone()
    if not p: flash("Product not found.","danger"); return redirect(url_for("home"))
    return render_template("product.html",p=p,recommendations=recommend(pid))

@app.route("/register",methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        if not name or not email or len(pw)<8: flash("Enter details; password must be at least 8 characters.","danger")
        else:
            try:
                db().execute("INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",(name,email,generate_password_hash(pw))); db().commit()
                flash("Account created. Please log in.","success"); return redirect(url_for("login"))
            except sqlite3.IntegrityError: flash("Email already registered.","danger")
    return render_template("auth.html",mode="Register")

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=db().execute("SELECT * FROM users WHERE email=?",(request.form.get("email","").strip().lower(),)).fetchone()
        if u and check_password_hash(u["password_hash"],request.form.get("password","")):
            session.clear(); session["uid"]=u["id"]; session["name"]=u["name"]; session["role"]=u["role"]
            return redirect(url_for("home"))
        flash("Invalid email or password.","danger")
    return render_template("auth.html",mode="Login")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/buy/<int:pid>",methods=["POST"])
@login_required
def buy(pid):
    p=db().execute("SELECT * FROM products WHERE id=?",(pid,)).fetchone()
    if not p: flash("Product not found.","danger"); return redirect(url_for("home"))
    try: qty=int(request.form.get("quantity",1))
    except ValueError: qty=1
    qty=max(1,min(qty,20)); total=round(p["price_inr"]*qty,2)
    score,reasons,status=fraud_check(session["uid"],qty,total)
    reason="; ".join(reasons) if reasons else "No demo risk rules triggered"
    cur=db().execute("INSERT INTO orders(user_id,product_id,quantity,total_inr,status,fraud_score,fraud_reasons) VALUES(?,?,?,?,?,?,?)",
                     (session["uid"],pid,qty,total,status,score,reason))
    db().commit()
    flash(f"Order #{cur.lastrowid}: {status}. Risk score {score}/100. No real payment was taken.","warning" if score>=50 else "success")
    return redirect(url_for("orders"))

@app.route("/orders")
@login_required
def orders():
    rows=db().execute("""SELECT o.*,p.name product_name FROM orders o JOIN products p ON p.id=o.product_id WHERE o.user_id=? ORDER BY o.created_at DESC""",(session["uid"],)).fetchall()
    return render_template("orders.html",orders=rows)

@app.route("/admin")
@login_required
def admin():
    if session.get("role")!="admin": flash("Admin only.","danger"); return redirect(url_for("home"))
    flagged=db().execute("""SELECT o.*,u.name buyer,p.name product_name FROM orders o JOIN users u ON u.id=o.user_id JOIN products p ON p.id=o.product_id WHERE o.status='Pending manual review'""").fetchall()
    return render_template("admin.html",flagged=flagged)

@app.route("/admin/review/<int:oid>",methods=["POST"])
@login_required
def review(oid):
    if session.get("role")!="admin": return redirect(url_for("home"))
    status="Approved after review" if request.form.get("decision")=="approve" else "Rejected after review"
    db().execute("UPDATE orders SET status=? WHERE id=? AND status='Pending manual review'",(status,oid)); db().commit()
    return redirect(url_for("admin"))

if __name__=="__main__":
    init_db()
    app.run(debug=True)
