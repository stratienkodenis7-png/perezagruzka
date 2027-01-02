import os
import io
import time
import json as json_lib
import urllib.request
import urllib.parse
import uuid
import secrets
import qrcode

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import Request as GoogleRequest

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }).encode()
    try:
        urllib.request.urlopen(url, data=data, timeout=5)
    except Exception as e:
        print("Telegram error:", e)

def send_telegram_to_user(telegram_id, text):
    if not TELEGRAM_TOKEN or not telegram_id:
        return False
    tg_id = str(telegram_id).strip()
    if not tg_id.isdigit():
        print("Telegram user error: telegram_id is not numeric:", tg_id)
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": tg_id,
            "text": text,
            "parse_mode": "HTML"
        }).encode()
        with urllib.request.urlopen(url, data=data, timeout=5) as resp:
            body = resp.read().decode("utf-8", "ignore")
            try:
                js = json_lib.loads(body)
                return bool(js.get("ok"))
            except Exception:
                return True
    except Exception as e:
        print("Telegram user error:", e)
        return False

def send_email_brevo(to_email, subject, html):
    api_key = os.environ.get("BREVO_API_KEY", "").strip()
    if not api_key:
        print("[EMAIL] BREVO_API_KEY not set, skip")
        return False
    from_addr = os.environ.get("SMTP_FROM", "").strip() or "noreply@perezagruzka.onrender.com"
    payload = {
        "sender": {"name": "Перезагрузка", "email": from_addr},
        "to": [{"email": to_email}],
        "subject": subject,
        "htmlContent": html,
    }
    try:
        r = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": api_key,
                "Content-Type": "application/json",
                "accept": "application/json",
            },
            json=payload,
            timeout=10,
        )
        if r.status_code in (200, 201, 202):
            return True
        print("Brevo error:", r.status_code, r.text[:300])
        return False
    except Exception as e:
        print("Brevo exception:", e)
        return False

def send_sms_smsru(phone, text):
    api_id = os.environ.get("SMSRU_API_ID", "").strip()
    if not api_id:
        print("[SMS] SMSRU_API_ID not set, skip")
        return False
    digits = ''.join(filter(str.isdigit, phone))
    if len(digits) == 11 and digits[0] == '8':
        digits = '7' + digits[1:]
    if len(digits) != 11:
        return False
    try:
        r = requests.get(
            "https://sms.ru/sms/send",
            params={"api_id": api_id, "to": digits, "msg": text, "json": 1},
            timeout=10,
        )
        data = r.json()
        return data.get("status") == "OK"
    except Exception as e:
        print("SMSRU error:", e)
        return False

from functools import wraps
from flask import (Flask, render_template, request, redirect,
                   url_for, flash, send_from_directory, current_app, session,
                   Response)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, User, RepairOrder, Product, CartItem, Order, OrderItem, SupportMessage, PushToken
from sqlalchemy import or_
from datetime import datetime, date, timedelta

app = Flask(__name__)


_fcm_creds = None
_fcm_project = None

def _get_fcm_credentials():
    global _fcm_creds, _fcm_project
    if _fcm_creds is not None:
        return _fcm_creds, _fcm_project
    sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
    if not sa_json:
        return None, None
    try:
        sa_info = json_lib.loads(sa_json)
    except Exception as e:
        print("FCM SA parse error:", e)
        return None, None
    try:
        creds = service_account.Credentials.from_service_account_info(
            sa_info,
            scopes=["https://www.googleapis.com/auth/firebase.messaging"]
        )
        _fcm_creds = creds
        _fcm_project = sa_info.get("project_id")
        return _fcm_creds, _fcm_project
    except Exception as e:
        print("FCM creds error:", e)
        return None, None

def send_push(user_id, title, body, url=None):
    creds, project_id = _get_fcm_credentials()
    if not creds or not project_id:
        return 0
    tokens = PushToken.query.filter_by(user_id=user_id).all()
    if not tokens:
        return 0
    try:
        if not creds.valid:
            creds.refresh(GoogleRequest())
    except Exception as e:
        print("FCM refresh error:", e)
        return 0
    api_url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    headers = {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json",
    }
    sent = 0
    for t in tokens:
        payload = {
            "message": {
                "token": t.token,
                "notification": {
                    "title": title,
                    "body": body,
                },
                "data": {
                    "title": title,
                    "body": body,
                    "url": url or "/"
                },
                "android": {
                    "priority": "HIGH",
                    "notification": {
                        "channel_id": "default",
                        "sound": "default"
                    }
                },
                "webpush": {
                    "headers": {"Urgency": "high"},
                    "notification": {
                        "title": title,
                        "body": body,
                        "icon": "https://perezagruzka.onrender.com/static/icon-192.png"
                    }
                }
            }
        }
        try:
            r = requests.post(api_url, headers=headers, json=payload, timeout=5)
            if r.status_code == 200:
                sent += 1
            else:
                print("FCM send error:", r.status_code, r.text[:300])
                if "UNREGISTERED" in r.text or "NOT_FOUND" in r.text or "INVALID_ARGUMENT" in r.text:
                    db.session.delete(t)
                    db.session.commit()
        except Exception as e:
            print("FCM send exception:", e)
    return sent


@app.after_request
def add_header(response):
    if response.mimetype == 'text/html':
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response


app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-me-in-prod")
db_url = os.environ.get("DATABASE_URL", "sqlite:///service.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def is_owner(user=None):
    u = user or current_user
    return u.is_authenticated and u.role == "owner"

def is_admin_or_owner(user=None):
    u = user or current_user
    return u.is_authenticated and (u.is_admin or u.role in ("admin", "owner"))

def is_staff(user=None):
    u = user or current_user
    return u.is_authenticated and (u.is_admin or u.role in ("master", "manager", "admin", "owner"))

def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not is_admin_or_owner():
            flash("Требуется доступ администратора", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper

def owner_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not is_owner():
            flash("Требуется доступ управляющего", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Требуется вход", "error")
                return redirect(url_for("login"))
            if current_user.role not in roles and not current_user.is_admin and current_user.role != "owner":
                flash("Нет доступа", "error")
                return redirect(url_for("index"))
            return f(*args, **kwargs)
        return wrapper
    return decorator

def seed_data():
    if not User.query.filter_by(username="admin").first():
        db.session.add(User(username="admin",
            password_hash=generate_password_hash("admin123"),
            is_admin=True, role="admin",
            verification_status="verified"))
    if not User.query.filter_by(username="owner").first():
        db.session.add(User(username="owner",
            password_hash=generate_password_hash("owner123"),
            is_admin=False, role="owner",
            verification_status="verified"))
    if Product.query.count() == 0:
        products = [
            Product(name="Чехол силиконовый iPhone 15", category="Чехлы", price=990, price_staff=790, stock=50,
                    description="Мягкий силиконовый чехол с защитой камеры"),
            Product(name="Защитное стекло Samsung A54", category="Стёкла", price=490, price_staff=390, stock=100,
                    description="Закалённое стекло 9H"),
            Product(name="Кабель USB-C 2м", category="Кабели", price=690, price_staff=550, stock=40,
                    description="Быстрая зарядка 60W"),
            Product(name="Power Bank 20000mAh", category="Питание", price=2490, price_staff=1990, stock=15,
                    description="Два порта USB, быстрая зарядка"),
            Product(name="Наушники TWS", category="Аудио", price=3490, price_staff=2790, stock=20,
                    description="Bluetooth 5.3, шумоподавление"),
        ]
        db.session.add_all(products)
    db.session.commit()

def normalize_phone(phone):
    if not phone:
        return ""
    digits = ''.join(filter(str.isdigit, phone))
    if len(digits) == 11 and digits[0] == '8':
        digits = '7' + digits[1:]
    elif len(digits) == 10:
        digits = '7' + digits
    if len(digits) == 11 and digits[0] == '7':
        return '+' + digits
    return phone.strip()

def product_price_for(product, user=None):
    u = user or current_user
    if is_staff(u) and product.price_staff is not None:
        return product.price_staff
    return product.price

def get_or_create_pickup_code(order):
    today = date.today()
    if (not order.pickup_code) or (order.pickup_code_date != today):
        suffix = secrets.token_hex(2).upper()
        order.pickup_code = f"ORD-{order.id}-{suffix}"
        order.pickup_code_date = today
        db.session.commit()
    return order.pickup_code

# ============ ГОСТЕВАЯ КОРЗИНА ============

def get_cart():
    if current_user.is_authenticated:
        result = {}
        for it in CartItem.query.filter_by(user_id=current_user.id).all():
            result[it.product_id] = it.quantity
        return result
    guest = session.get('guest_cart') or {}
    out = {}
    for k, v in guest.items():
        try:
            out[int(k)] = int(v)
        except (ValueError, TypeError):
            continue
    return out

def _save_guest_cart(cart):
    session['guest_cart'] = {str(k): int(v) for k, v in cart.items() if v > 0}
    session.modified = True

def cart_add_item(product_id, qty=1):
    if current_user.is_authenticated:
        item = CartItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
        if item:
            item.quantity += qty
        else:
            item = CartItem(user_id=current_user.id, product_id=product_id, quantity=qty)
            db.session.add(item)
        db.session.commit()
        return item.quantity
    cart = get_cart()
    cart[product_id] = cart.get(product_id, 0) + qty
    _save_guest_cart(cart)
    return cart[product_id]

def cart_set_item(product_id, qty):
    if current_user.is_authenticated:
        item = CartItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
        if qty <= 0:
            if item:
                db.session.delete(item)
                db.session.commit()
            return 0
        if item:
            item.quantity = qty
        else:
            db.session.add(CartItem(user_id=current_user.id, product_id=product_id, quantity=qty))
        db.session.commit()
        return qty
    cart = get_cart()
    if qty <= 0:
        cart.pop(product_id, None)
    else:
        cart[product_id] = qty
    _save_guest_cart(cart)
    return max(0, qty)

def cart_remove_item(product_id):
    if current_user.is_authenticated:
        item = CartItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
        if item:
            db.session.delete(item)
            db.session.commit()
        return
    cart = get_cart()
    cart.pop(product_id, None)
    _save_guest_cart(cart)

def cart_clear():
    if current_user.is_authenticated:
        CartItem.query.filter_by(user_id=current_user.id).delete()
        db.session.commit()
    else:
        _save_guest_cart({})

def migrate_guest_cart_to_user(user_id):
    guest = session.get('guest_cart')
    if not guest:
        return
    for pid_str, qty in guest.items():
        try:
            pid = int(pid_str)
            q = int(qty)
        except (ValueError, TypeError):
            continue
        if q <= 0:
            continue
        product = db.session.get(Product, pid)
        if not product or product.is_defective:
            continue
        existing = CartItem.query.filter_by(user_id=user_id, product_id=pid).first()
        if existing:
            existing.quantity += q
        else:
            db.session.add(CartItem(user_id=user_id, product_id=pid, quantity=q))
    db.session.commit()
    session.pop('guest_cart', None)


class CartLine:
    __slots__ = ('product', 'quantity', 'product_id', 'id')
    def __init__(self, product, quantity, product_id):
        self.product = product
        self.quantity = quantity
        self.product_id = product_id
        self.id = product_id

# ============ ВЕРИФИКАЦИЯ ============

def generate_verify_code():
    return f"{secrets.randbelow(1000000):06d}"

def _send_code_to_user(u, channel):
    code = generate_verify_code()
    u.verify_code = code
    u.code_expires = datetime.utcnow() + timedelta(minutes=10)
    u.verify_sent_at = datetime.utcnow()
    u.verify_channel = channel

    sent = False
    if channel == "telegram":
        if str(u.telegram_id or "").strip().isdigit():
            sent = send_telegram_to_user(
                u.telegram_id,
                f"🔐 Код подтверждения: <b>{code}</b>\nДействует 10 минут."
            )
    elif channel == "email":
        if u.email:
            sent = send_email_brevo(
                u.email,
                "Код подтверждения — Перезагрузка",
                f"<p>Ваш код: <b style='font-size:22px;letter-spacing:4px'>{code}</b></p>"
                f"<p>Действует 10 минут.</p>"
            )
    elif channel == "sms":
        if u.phone:
            sent = send_sms_smsru(u.phone, f"Перезагрузка: код {code}")

    db.session.commit()
    return sent, code

def _verify_send_logic(channel):
    u = current_user
    if channel == "email" and not u.email:
        flash("Сначала укажите email в профиле.", "error")
        return
    if channel == "telegram" and not u.telegram_id:
        flash("Сначала укажите Telegram ID в профиле (числовой ID из @userinfobot).", "error")
        return
    if channel == "sms" and not u.phone:
        flash("Сначала укажите телефон в профиле.", "error")
        return

    if channel == "telegram" and not str(u.telegram_id).strip().isdigit():
        flash("Telegram ID должен быть числом (например 123456789), а не @username. "
              "Узнайте в @userinfobot и отправьте /start боту @Peregruzka_service_bot.", "error")
        return

    sent, code = _send_code_to_user(u, channel)

    if sent:
        u.verification_status = "pending"
        db.session.commit()
        ch_name = {"email": "почту", "telegram": "Telegram", "sms": "SMS"}[channel]
        flash(f"Код отправлен на {ch_name}. Проверьте в течение 10 минут.", "success")
    else:
        flash(f"Не удалось отправить через {channel}. Попробуйте другой канал.", "error")
        if os.environ.get("VERIFY_DEBUG", "0") == "1":
            flash(f"[DEBUG] Код: {code}", "success")

# ============ БАЗОВЫЕ МАРШРУТЫ ============

@app.route("/", methods=["GET", "HEAD"])
def index():
    return render_template("index.html")

@app.route("/requisites")
def requisites():
    return render_template("requisites.html")

@app.route("/repair", methods=["GET", "POST"])
@login_required
def repair():
    if request.method == "POST":
        if current_user.verification_status != "verified":
            flash("Подтвердите аккаунт, чтобы оставить заявку на ремонт. Перейдите в профиль.", "error")
            return redirect(url_for("profile"))
        order = RepairOrder(
            customer_name=request.form["customer_name"].strip(),
            phone=normalize_phone(request.form["phone"]),
            device=request.form["device"].strip(),
            problem=request.form["problem"].strip(),
        )
        db.session.add(order)
        db.session.commit()
        send_telegram(f"🔧 <b>Новая заявка №{order.id}</b>\n"
                      f"Клиент: {order.customer_name}\n"
                      f"Телефон: {order.phone}\n"
                      f"Устройство: {order.device}\n"
                      f"Проблема: {order.problem}")
        flash(f"Заявка №{order.id} принята! Мы свяжемся с вами.", "success")
        return redirect(url_for("repair"))
    return render_template("repair.html")

@app.route("/repair/track", methods=["GET", "POST"])
def repair_track():
    orders = None
    query = ""
    if request.method == "POST":
        query = request.form.get("query", "").strip()
        if query:
            digits = ''.join(filter(str.isdigit, query))
            if digits and len(digits) <= 6:
                order = db.session.get(RepairOrder, int(digits))
                orders = [order] if order else []
            elif digits:
                norm = normalize_phone(digits)
                orders = RepairOrder.query.filter_by(phone=norm).order_by(RepairOrder.id.desc()).all()
            else:
                orders = []
    return render_template("repair_track.html", orders=orders, query=query)

@app.route("/shop")
def shop():
    category = request.args.get("category")
    q = Product.query.filter_by(is_defective=False)
    if category:
        q = q.filter_by(category=category)
    products = q.all()
    categories = [c[0] for c in db.session.query(Product.category).filter(Product.is_defective == False).distinct()]

    cart_qty = get_cart()

    return render_template("shop.html", products=products,
                           categories=categories, cart_qty=cart_qty,
                           staff=is_staff())

@app.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id):
    product = db.session.get(Product, product_id)
    if not product or product.is_defective:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return {"ok": False, "error": "not found"}, 404
        flash("Товар не найден", "error")
        return redirect(url_for("shop"))
    qty = cart_add_item(product_id, 1)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return {"ok": True, "qty": qty}
    return redirect(request.referrer or url_for("shop"))

@app.route("/cart/set/<int:product_id>", methods=["POST"])
def cart_set(product_id):
    qty = int(request.form.get("quantity", 1))
    cart_set_item(product_id, qty)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return {"ok": True, "qty": max(0, qty)}
    return redirect(request.referrer or url_for("shop"))

@app.route("/buy-now/<int:product_id>", methods=["GET", "POST"])
def buy_now(product_id):
    product = db.session.get(Product, product_id)
    if not product or product.stock == 0 or product.is_defective:
        flash("Товар недоступен", "error")
        return redirect(url_for("shop"))
    cart_clear()
    cart_add_item(product_id, 1)
    return redirect(url_for("cart"))

@app.route("/cart")
def cart():
    cart_dict = get_cart()
    items = []
    for pid, qty in cart_dict.items():
        p = db.session.get(Product, pid)
        if not p or p.is_defective:
            continue
        items.append(CartLine(p, qty, pid))
    total = sum(product_price_for(it.product) * it.quantity for it in items)
    return render_template("cart.html", items=items, total=total,
                           staff=is_staff(),
                           price_for=lambda p: product_price_for(p))

@app.route("/cart/remove/<int:item_id>", methods=["POST"])
def cart_remove(item_id):
    cart_remove_item(item_id)
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    if current_user.verification_status != "verified":
        flash("Подтвердите аккаунт, чтобы оформить заказ. Перейдите в профиль.", "error")
        return redirect(url_for("profile"))
    items = CartItem.query.filter_by(user_id=current_user.id).all()
    if not items:
        flash("Корзина пуста", "error")
        return redirect(url_for("cart"))

    total = sum(product_price_for(i.product) * i.quantity for i in items)
    delivery_method = request.form.get("delivery_method", "pickup")
    payment_method = request.form.get("payment_method", "cash")

    order = Order(
        user_id=current_user.id,
        total=total,
        delivery_method=delivery_method,
        pickup_address=request.form.get("pickup_address"),
        address=request.form.get("address"),
        full_name=request.form.get("full_name"),
        phone=normalize_phone(request.form.get("phone")),
        payment_method=payment_method,
        cash_payment=request.form.get("cash_payment") if payment_method == "cash" else None,
        need_change=bool(request.form.get("need_change")),
        change_from=float(request.form["change_from"]) if request.form.get("change_from") else None,
    )
    db.session.add(order)
    db.session.flush()

    for i in items:
        db.session.add(OrderItem(order_id=order.id, product_id=i.product_id,
                                 quantity=i.quantity, price=product_price_for(i.product)))
        i.product.stock = max(0, i.product.stock - i.quantity)
        db.session.delete(i)

    db.session.commit()

    if delivery_method == "pickup":
        delivery_text = f"Самовывоз: {order.pickup_address}"
    else:
        delivery_text = f"Доставка: {order.address}\nФИО: {order.full_name}\nТелефон: {order.phone}"

    pay_text = "Онлайн" if payment_method == "online" else f"При получении ({'наличные' if order.cash_payment == 'cash' else 'карта'})"
    if order.cash_payment == "cash" and order.need_change and order.change_from:
        pay_text += f", сдача с {int(order.change_from)} ₽"

    send_telegram(f"🛒 <b>Новый заказ №{order.id}</b>\n"
                  f"Сумма: {total} ₽\n"
                  f"{delivery_text}\n"
                  f"Оплата: {pay_text}")

    flash(f"Заказ №{order.id} оформлен!", "success")
    return redirect(url_for("shop"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        if User.query.filter_by(username=username).first():
            flash("Логин занят", "error")
        elif len(password) < 6:
            flash("Пароль минимум 6 символов", "error")
        else:
            user = User(
                username=username,
                password_hash=generate_password_hash(password),
                phone=normalize_phone(request.form.get("phone", ""))
            )
            db.session.add(user)
            db.session.commit()
            session["app_mode"] = "client"
            login_user(user)
            migrate_guest_cart_to_user(user.id)
            return redirect(url_for("index"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    app_mode = request.args.get("app") or request.form.get("app") or ""
    if request.method == "POST":
        user = User.query.filter_by(username=request.form["username"].strip()).first()
        if user and check_password_hash(user.password_hash, request.form["password"]):
            if user.is_blocked:
                flash("Ваша учётка заблокирована. Обратитесь в поддержку.", "error")
                return render_template("login.html", app_mode=app_mode)
            if app_mode == "staff":
                if user.role == "client" and not user.is_admin:
                    flash("У вас нет доступа. Установите клиентское приложение «Перезагрузка».", "error")
                    return render_template("login.html", app_mode=app_mode)
            else:
                if user.role in ("master", "manager"):
                    flash("Это учётка сотрудника, используйте приложение «Сотрудник».", "error")
                    return render_template("login.html", app_mode=app_mode)
            session["app_mode"] = "staff" if app_mode == "staff" else "client"
            login_user(user)
            migrate_guest_cart_to_user(user.id)
            if app_mode == "staff":
                return redirect(url_for("staff"))
            return redirect(request.args.get("next") or url_for("index"))
        flash("Неверный логин или пароль", "error")
    return render_template("login.html", app_mode=app_mode)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    session.pop("app_mode", None)
    return redirect(url_for("index"))

# ============ ВОССТАНОВЛЕНИЕ ПАРОЛЯ ============

@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if current_user.is_authenticated:
        return redirect(url_for("profile"))
    found_user = None
    q = ""
    if request.method == "POST":
        action = request.form.get("action")
        if action == "send":
            uid = request.form.get("uid")
            channel = request.form.get("channel")
            u = db.session.get(User, int(uid)) if (uid and uid.isdigit()) else None
            if not u or channel not in ("email", "telegram", "sms"):
                flash("Некорректный запрос.", "error")
                return redirect(url_for("forgot"))
            if channel == "email" and not u.email:
                flash("У аккаунта не указан email.", "error")
                return redirect(url_for("forgot"))
            if channel == "telegram" and not (u.telegram_id and str(u.telegram_id).strip().isdigit()):
                flash("У аккаунта не указан корректный числовой Telegram ID.", "error")
                return redirect(url_for("forgot"))
            if channel == "sms" and not u.phone:
                flash("У аккаунта не указан телефон.", "error")
                return redirect(url_for("forgot"))

            sent, code = _send_code_to_user(u, channel)
            if sent:
                session["reset_user_id"] = u.id
                session["reset_channel"] = channel
                flash("Код отправлен. Введите его и задайте новый пароль.", "success")
                return redirect(url_for("reset_password"))
            else:
                flash(f"Не удалось отправить код через {channel}. Попробуйте другой канал или напишите на perezagruzka.klients@gmail.com.", "error")
                if os.environ.get("VERIFY_DEBUG", "0") == "1":
                    flash(f"[DEBUG] Код: {code}", "success")
                found_user = u
        else:
            q = (request.form.get("query") or "").strip()
            if q:
                filters = [User.username == q, User.email == q, User.phone == q]
                norm = normalize_phone(q)
                if norm and norm != q:
                    filters.append(User.phone == norm)
                u = User.query.filter(or_(*filters)).first()
                if not u:
                    flash("Пользователь не найден.", "error")
                else:
                    found_user = u
    return render_template("forgot.html", found_user=found_user, q=q)

@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if current_user.is_authenticated:
        return redirect(url_for("profile"))
    uid = session.get("reset_user_id")
    u = db.session.get(User, uid) if uid else None
    if not u:
        flash("Сначала запросите восстановление пароля.", "error")
        return redirect(url_for("forgot"))

    if request.method == "POST":
        code = (request.form.get("code") or "").strip()
        new_pw = request.form.get("password") or ""
        confirm_pw = request.form.get("password2") or ""
        if not u.verify_code or not u.code_expires or datetime.utcnow() > u.code_expires:
            flash("Код истёк или не запрошен. Запросите новый.", "error")
            return redirect(url_for("forgot"))
        if code != u.verify_code:
            flash("Неверный код.", "error")
            return render_template("reset_password.html", user=u)
        if len(new_pw) < 6:
            flash("Пароль минимум 6 символов.", "error")
            return render_template("reset_password.html", user=u)
        if new_pw != confirm_pw:
            flash("Пароли не совпадают.", "error")
            return render_template("reset_password.html", user=u)

        u.password_hash = generate_password_hash(new_pw)
        if u.verify_channel == "email":
            u.email_verified = True
        elif u.verify_channel == "telegram":
            u.telegram_verified = True
        if u.verification_status != "verified":
            u.verification_status = "verified"
        u.verify_code = None
        u.code_expires = None
        db.session.commit()
        session.pop("reset_user_id", None)
        session.pop("reset_channel", None)
        flash("Пароль успешно изменён. Войдите с новым паролем.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", user=u)

# ============ ПРОФИЛЬ ============

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        current_user.full_name = request.form.get("full_name", "").strip() or None
        current_user.phone = normalize_phone(request.form.get("phone", ""))
        new_email = (request.form.get("email", "") or "").strip() or None
        if new_email != current_user.email:
            current_user.email = new_email
            current_user.email_verified = False
            if current_user.verification_status == "verified":
                current_user.verification_status = "unverified"
        new_tg = (request.form.get("telegram_id", "") or "").strip() or None
        if new_tg != current_user.telegram_id:
            current_user.telegram_id = new_tg
            current_user.telegram_verified = False
            if current_user.verification_status == "verified":
                current_user.verification_status = "unverified"

        birth = request.form.get("birth_date", "").strip()
        if birth:
            try:
                current_user.birth_date = datetime.strptime(birth, "%Y-%m-%d").date()
            except ValueError:
                current_user.birth_date = None
        else:
            current_user.birth_date = None

        file = request.files.get("avatar_file")
        if file and file.filename:
            ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "png"
            if ext in ("png", "jpg", "jpeg", "gif", "webp"):
                fname = f"{current_user.id}_{uuid.uuid4().hex[:8]}.{ext}"
                folder = os.path.join(app.static_folder, "avatars")
                os.makedirs(folder, exist_ok=True)
                file.save(os.path.join(folder, fname))
                current_user.avatar = f"/static/avatars/{fname}"

        db.session.commit()
        flash("Профиль обновлён", "success")
        return redirect(url_for("profile"))

    active_orders = Order.query.filter_by(user_id=current_user.id, archived=False).order_by(Order.id.desc()).all()
    for o in active_orders:
        if not o.client_seen:
            o.client_seen = True
    db.session.commit()

    return render_template("profile.html", active_orders=active_orders)

@app.route("/profile/delete", methods=["POST"])
@login_required
def profile_delete():
    uid = current_user.id
    CartItem.query.filter_by(user_id=uid).delete()
    SupportMessage.query.filter_by(user_id=uid).delete()
    PushToken.query.filter_by(user_id=uid).delete()
    Order.query.filter_by(user_id=uid).update({Order.user_id: None})
    db.session.delete(current_user._get_current_object())
    db.session.commit()
    logout_user()
    session.pop("app_mode", None)
    flash("Аккаунт удалён", "success")
    return redirect(url_for("index"))

@app.route("/push/subscribe", methods=["POST"])
@login_required
def push_subscribe():
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()
    if not token:
        return {"ok": False}, 400
    existing = PushToken.query.filter_by(token=token).first()
    if existing:
        existing.user_id = current_user.id
    else:
        db.session.add(PushToken(user_id=current_user.id, token=token))
    db.session.commit()
    return {"ok": True}

@app.route("/push/test")
@login_required
def push_test():
    tokens = PushToken.query.filter_by(user_id=current_user.id).all()
    if not tokens:
        return {"ok": False, "error": "no tokens for current user"}, 400
    sent = send_push(current_user.id, "Тестовое уведомление", "Это тестовый push из Перезагрузки", url="/")
    return {"ok": sent > 0, "tokens": len(tokens), "sent": sent}

# ============ ВЕРИФИКАЦИЯ — МАРШРУТЫ ============

@app.route("/verify/send", methods=["POST"])
def verify_send():
    if not current_user.is_authenticated:
        return redirect(url_for("login"))
    channel = (request.form.get("channel") or "").strip()
    if channel not in ("email", "telegram", "sms"):
        flash("Неизвестный канал", "error")
        return redirect(url_for("profile"))
    _verify_send_logic(channel)
    return redirect(url_for("profile"))

@app.route("/verify/confirm", methods=["POST"])
def verify_confirm():
    if not current_user.is_authenticated:
        return redirect(url_for("login"))
    code = (request.form.get("code") or "").strip()
    u = current_user
    if not u.verify_code or not u.code_expires:
        flash("Сначала запросите код.", "error")
        return redirect(url_for("profile"))
    if datetime.utcnow() > u.code_expires:
        flash("Код истёк. Запросите новый.", "error")
        return redirect(url_for("profile"))
    if code != u.verify_code:
        flash("Неверный код.", "error")
        return redirect(url_for("profile"))

    u.verification_status = "verified"
    if u.verify_channel == "email":
        u.email_verified = True
    elif u.verify_channel == "telegram":
        u.telegram_verified = True
    u.verify_code = None
    u.code_expires = None
    db.session.commit()
    flash("Аккаунт подтверждён!", "success")
    return redirect(url_for("profile"))

@app.route("/verify/bypass", methods=["POST"])
def verify_bypass():
    if not current_user.is_authenticated:
        return redirect(url_for("login"))
    u = current_user
    if u.verification_status == "verified":
        return redirect(url_for("profile"))
    u.verification_status = "manual_review"
    db.session.commit()

    send_telegram(f"⚠ <b>Неподтверждённый аккаунт</b>\n"
                  f"Пользователь: {u.username} (ID {u.id})\n"
                  f"Телефон: {u.phone or '—'}\n"
                  f"Email: {u.email or '—'}\n"
                  f"Telegram: {u.telegram_id or '—'}")
    for admin_u in User.query.filter(or_(User.is_admin == True, User.role.in_(["admin", "owner"]))).all():
        try:
            send_push(admin_u.id, "Неподтверждённый аккаунт",
                      f"{u.username} требует ручной проверки", url="/admin/verify")
        except Exception as e:
            print("push verify bypass:", e)

    flash("Заявка на ручную проверку отправлена. Сотрудник проверит аккаунт.", "success")
    return redirect(url_for("profile"))

# ============ БЕЙДЖИ (по разделам) ============

@app.route("/api/notifications/count")
def notifications_count():
    if not current_user.is_authenticated:
        return {
            "profile": 0, "support": 0, "repairs": 0,
            "orders": 0, "verify": 0, "pickup": 0, "admin_total": 0,
        }
    u = current_user
    res = {
        "profile": 0, "support": 0, "repairs": 0,
        "orders": 0, "verify": 0, "pickup": 0, "admin_total": 0,
    }
    if is_staff(u):
        res["repairs"] = RepairOrder.query.filter_by(staff_seen=False, archived=False).count()
        res["orders"] = Order.query.filter_by(staff_seen=False, archived=False).count()
        res["support"] = SupportMessage.query.filter_by(seen=False, is_from_support=False).count()
        res["verify"] = User.query.filter_by(verification_status="manual_review").count()
        res["pickup"] = Order.query.filter_by(status="ready", archived=False).count()
        res["admin_total"] = res["repairs"] + res["orders"] + res["support"] + res["verify"]
    else:
        res["profile"] = Order.query.filter_by(user_id=u.id, client_seen=False).count()
        res["support"] = SupportMessage.query.filter_by(user_id=u.id, is_from_support=True, seen=False).count()
    return res

# ============ ПРОВЕРКА ОБНОВЛЕНИЙ ПРИЛОЖЕНИЯ ============

_update_cache = {"ts": 0, "data": None}
REPO_SLUG = "stratiokodenis7-png/perezagruzka"


def _fetch_latest_release():
    """Возвращает данные о последнем релизе или None.
    Использует HTML-редирект GitHub (без API rate limit),
    при неудаче — fallback на GitHub API."""
    # 1) HTML-редирект: GET https://github.com/USER/REPO/releases/latest -> 302 c Location
    try:
        r = requests.get(
            f"https://github.com/{REPO_SLUG}/releases/latest",
            headers={"User-Agent": "PeregruzkaServer/1.0"},
            timeout=8,
            allow_redirects=False,
        )
        loc = r.headers.get("Location") or r.headers.get("location") or ""
        if "/releases/tag/" in loc:
            tag = loc.split("/releases/tag/")[-1].strip().split("?")[0].split("/")[0]
            if tag:
                base = f"https://github.com/{REPO_SLUG}/releases/download/{tag}"
                return {
                    "ok": True,
                    "tag": tag,
                    "latest": tag.lstrip("v"),
                    "client_url": f"{base}/perezagruzka-client.apk",
                    "staff_url": f"{base}/perezagruzka-staff.apk",
                    "page_url": f"https://github.com/{REPO_SLUG}/releases/tag/{tag}",
                    "_source": "html",
                }
        else:
            print("html update: unexpected status", r.status_code)
    except Exception as e:
        print("html update error:", e)

    # 2) Fallback на GitHub API
    try:
        r = requests.get(
            f"https://api.github.com/repos/{REPO_SLUG}/releases/latest",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "PeregruzkaServer"},
            timeout=8,
        )
        if r.status_code == 200:
            j = r.json()
            tag = j.get("tag_name") or ""
            assets = j.get("assets") or []
            client_url = next(
                (a.get("browser_download_url") for a in assets if a.get("name") == "perezagruzka-client.apk"),
                j.get("html_url"),
            )
            staff_url = next(
                (a.get("browser_download_url") for a in assets if a.get("name") == "perezagruzka-staff.apk"),
                j.get("html_url"),
            )
            return {
                "ok": True,
                "tag": tag,
                "latest": tag.lstrip("v"),
                "client_url": client_url,
                "staff_url": staff_url,
                "page_url": j.get("html_url"),
                "_source": "api",
            }
        print("GitHub API update status:", r.status_code)
    except Exception as e:
        print("api update error:", e)

    return None


@app.route("/api/app/update")
def api_app_update():
    now = time.time()
    if _update_cache["data"] and (now - _update_cache["ts"] < 300):
        return _update_cache["data"]

    data = _fetch_latest_release()
    if data:
        _update_cache["ts"] = now
        _update_cache["data"] = data
        return data

    # Если не получилось — отдаём кэш, если есть, иначе 200 с ok:false (НЕ 502!)
    if _update_cache["data"]:
        return _update_cache["data"]
    return {"ok": False, "error": "unavailable"}, 200

# ============ МОИ ЗАКАЗЫ + QR ============

@app.route("/my-orders")
@login_required
def my_orders():
    active = Order.query.filter_by(user_id=current_user.id, archived=False).order_by(Order.id.desc()).all()
    history = Order.query.filter(Order.user_id == current_user.id).filter(
        or_(Order.archived == True, Order.status == "issued")
    ).order_by(Order.id.desc()).all()
    show_history = request.args.get("history") == "1"
    codes = {}
    for o in active:
        if o.status == "ready":
            codes[o.id] = get_or_create_pickup_code(o)
        if not o.client_seen:
            o.client_seen = True
    db.session.commit()
    return render_template("my_orders.html",
                           active=active, history=history,
                           show_history=show_history, codes=codes)

@app.route("/qr/<int:order_id>")
@login_required
def qr(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        return "Not found", 404
    if order.user_id != current_user.id and not is_staff():
        return "Forbidden", 403
    if order.status != "ready":
        return "QR доступен только для заказов в статусе 'ready'", 400
    code = get_or_create_pickup_code(order)
    img = qrcode.make(code)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png",
                    headers={"Cache-Control": "no-store"})

# ============ ВЫДАЧА ЗАКАЗОВ (СОТРУДНИК) ============

@app.route("/staff/pickup")
@role_required("master", "manager", "admin", "owner")
def staff_pickup():
    ready = Order.query.filter_by(status="ready", archived=False).order_by(Order.id.desc()).all()
    return render_template("staff_pickup.html", ready=ready, current_user=current_user)

@app.route("/staff/pickup/find", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def staff_pickup_find():
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip().upper()
    if not code:
        return {"ok": False, "error": "Пустой код"}, 400
    order = Order.query.filter_by(pickup_code=code).first()
    if not order:
        return {"ok": False, "error": "Код не найден"}, 404
    if order.status != "ready":
        return {"ok": False, "error": f"Заказ в статусе '{order.status}', а не 'ready'"}, 400
    if order.pickup_code_date != date.today():
        return {"ok": False, "error": "Код устарел — попросите клиента обновить QR"}, 400
    items = [{
        "name": i.product.name if i.product else "—",
        "qty": i.quantity,
        "price": i.price,
    } for i in order.items]
    return {
        "ok": True,
        "order": {
            "id": order.id,
            "total": order.total,
            "full_name": order.full_name or "",
            "phone": order.phone or "",
            "delivery_method": order.delivery_method,
            "pickup_address": order.pickup_address or "",
            "address": order.address or "",
            "items": items,
        }
    }

@app.route("/staff/pickup/issue", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def staff_pickup_issue():
    data = request.get_json(silent=True) or {}
    order_id = data.get("order_id")
    order = db.session.get(Order, int(order_id)) if order_id else None
    if not order:
        return {"ok": False, "error": "Заказ не найден"}, 404
    if order.status != "ready":
        return {"ok": False, "error": "Заказ не в статусе ready"}, 400
    order.status = "issued"
    order.archived = True
    order.last_status_by = current_user.username
    order.client_seen = False
    db.session.commit()
    if order.user_id:
        try:
            send_push(order.user_id, "Заказ выдан",
                      f"Заказ №{order.id} выдан. Спасибо!",
                      url="/my-orders")
        except Exception as e:
            print("push issued error:", e)
    send_telegram(f"✅ <b>Заказ №{order.id} выдан</b>\n"
                  f"Сотрудник: {current_user.username}")
    return {"ok": True}

@app.route("/staff/pickup/reject", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def staff_pickup_reject():
    data = request.get_json(silent=True) or {}
    order_id = data.get("order_id")
    reason = (data.get("reason") or "not_fit").strip()
    order = db.session.get(Order, int(order_id)) if order_id else None
    if not order:
        return {"ok": False, "error": "Заказ не найден"}, 404
    if reason not in ("not_fit", "defect"):
        return {"ok": False, "error": "Неверная причина"}, 400

    order.status = "issued"
    order.archived = True
    order.last_status_by = current_user.username
    order.client_seen = False

    if reason == "defect":
        for oi in order.items:
            if oi.product:
                oi.product.is_defective = True
                oi.product.stock = 0

    db.session.commit()

    reason_text = "Товар не подошёл" if reason == "not_fit" else "Брак"
    if order.user_id:
        try:
            send_push(order.user_id, "Заказ отклонён",
                      f"Заказ №{order.id}: {reason_text}",
                      url="/my-orders")
        except Exception as e:
            print("push reject error:", e)
    send_telegram(f"❌ <b>Отказ по заказу №{order.id}</b>\n"
                  f"Причина: {reason_text}\n"
                  f"Сотрудник: {current_user.username}")
    return {"ok": True, "reason": reason}

# ============ АДМИН: ВЕРИФИКАЦИЯ ============

@app.route("/admin/verify")
@admin_required
def admin_verify():
    users = User.query.filter_by(verification_status="manual_review").order_by(User.id.desc()).all()
    return render_template("admin_verify.html", users=users)

@app.route("/admin/verify/<int:uid>/approve", methods=["POST"])
@admin_required
def admin_verify_approve(uid):
    u = db.session.get(User, uid)
    if u:
        u.verification_status = "verified"
        db.session.commit()
        flash(f"Пользователь {u.username} подтверждён", "success")
    return redirect(url_for("admin_verify"))

@app.route("/admin/verify/<int:uid>/reject", methods=["POST"])
@admin_required
def admin_verify_reject(uid):
    u = db.session.get(User, uid)
    if u:
        u.verification_status = "unverified"
        db.session.commit()
        flash(f"Пользователь {u.username} отклонён", "success")
    return redirect(url_for("admin_verify"))

# ============ АДМИН: БРАК ============

@app.route("/admin/defective")
@admin_required
def admin_defective():
    products = Product.query.filter_by(is_defective=True).order_by(Product.id.desc()).all()
    return render_template("admin_defective.html", products=products)

# ============ АДМИНКА ============

@app.route("/admin")
@admin_required
def admin():
    return render_template("admin.html")

@app.route("/admin/repair/<int:repair_id>/archive", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def archive_repair(repair_id):
    r = db.session.get(RepairOrder, repair_id)
    if r:
        r.archived = True
        db.session.commit()
    return redirect(request.referrer or url_for("admin"))

@app.route("/admin/repair/<int:repair_id>/unarchive", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def unarchive_repair(repair_id):
    r = db.session.get(RepairOrder, repair_id)
    if r:
        r.archived = False
        db.session.commit()
    return redirect(request.referrer or url_for("admin"))

@app.route("/admin/repair/<int:rid>/status", methods=["POST"])
@role_required("master", "manager", "admin", "owner")
def admin_repair_status(rid):
    order = db.session.get(RepairOrder, rid)
    if order:
        old_status = order.status
        order.status = request.form["status"]
        if request.form.get("price"):
            order.price = float(request.form["price"])
        order.last_status_by = current_user.username
        order.client_seen = False
        db.session.commit()

        if order.status == "done" and old_status != "done":
            client = User.query.filter_by(phone=normalize_phone(order.phone)).first()
            if client:
                db.session.add(SupportMessage(
                    user_id=client.id,
                    is_from_support=True,
                    text=f"✅ Ваша заявка №{order.id} готова! "
                         f"Устройство: {order.device}. "
                         f"Стоимость: {order.price} ₽. "
                         f"Заберите по адресу: г. Волгоград, Советский район, пр. Университетский, 51 "
                         f"или Центральный район, ул. Комсомольская, 10."
                ))
                db.session.commit()
                send_telegram(f"✅ <b>Ваша заявка №{order.id} готова!</b>\n"
                              f"Устройство: {order.device}\n"
                              f"Стоимость: {order.price} ₽")
                try:
                    send_push(client.id, "Ремонт готов",
                              f"Заявка №{order.id} готова. Стоимость: {order.price} ₽",
                              url="/repair/track")
                except Exception as e:
                    print("push repair error:", e)

            send_telegram(f"✅ <b>Заявка №{order.id} выполнена</b>\n"
                          f"Клиент: {order.customer_name}\n"
                          f"Устройство: {order.device}\n"
                          f"Цена: {order.price} ₽")

    return redirect(request.referrer or url_for("admin_repairs"))

@app.route("/admin/product/add", methods=["POST"])
@admin_required
def admin_product_add():
    price_staff = None
    if is_owner() and request.form.get("price_staff"):
        price_staff = float(request.form["price_staff"])
    db.session.add(Product(
        name=request.form["name"],
        category=request.form.get("category", ""),
        description=request.form.get("description", ""),
        price=float(request.form["price"]),
        price_staff=price_staff,
        stock=int(request.form["stock"]),
    ))
    db.session.commit()
    return redirect(url_for("admin"))

@app.route("/admin/product/delete/<int:pid>", methods=["POST"])
@admin_required
def admin_product_delete(pid):
    p = db.session.get(Product, pid)
    if p:
        db.session.delete(p)
        db.session.commit()
    return redirect(url_for("admin"))

@app.route("/service-worker.js")
def service_worker():
    response = send_from_directory(current_app.static_folder, "service-worker.js")
    response.headers["Content-Type"] = "text/javascript"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/firebase-messaging-sw.js")
def firebase_messaging_sw():
    response = send_from_directory(current_app.static_folder, "firebase-messaging-sw.js")
    response.headers["Content-Type"] = "text/javascript"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/.well-known/assetlinks.json")
def assetlinks():
    data = [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": "com.onrender.perezagruzka.twa",
            "sha256_cert_fingerprints": [
                "F0:6E:31:91:3C:40:0A:83:E3:ED:35:F3:F9:4F:04:1D:D5:7B:3D:58:FB:BA:42:22:DA:98:CA:84:E1:03:A8:49:4C"
            ]
        }
    }]
    return current_app.response_class(
        json_lib.dumps(data),
        mimetype="application/json"
    )

@app.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        text = request.form.get("text", "").strip()
        if text:
            db.session.add(SupportMessage(
                user_id=current_user.id,
                is_from_support=False,
                text=text,
                seen=False
            ))
            db.session.commit()
            send_telegram(f"💬 <b>Сообщение в поддержку</b>\n"
                          f"От: {current_user.username}\n"
                          f"Текст: {text}")
        return redirect(url_for("support"))

    messages = SupportMessage.query.filter_by(user_id=current_user.id).order_by(SupportMessage.created_at).all()
    SupportMessage.query.filter_by(user_id=current_user.id, is_from_support=True, seen=False).update({"seen": True})
    db.session.commit()
    return render_template("support.html", messages=messages)

@app.route("/admin/support")
@role_required("manager", "admin", "owner")
def admin_support():
    users_ids = [r[0] for r in db.session.query(SupportMessage.user_id).distinct().all()]
    users = User.query.filter(User.id.in_(users_ids)).all()
    return render_template("admin_support.html", users=users)

@app.route("/admin/support/<int:user_id>", methods=["GET", "POST"])
@role_required("manager", "admin", "owner")
def admin_support_dialog(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return redirect(url_for("admin_support"))

    if request.method == "POST":
        text = request.form.get("text", "").strip()
        if text:
            db.session.add(SupportMessage(
                user_id=user_id,
                is_from_support=True,
                text=text,
                seen=False
            ))
            db.session.commit()
            try:
                send_push(user_id, "Новое сообщение от поддержки", text[:150], url="/support")
            except Exception as e:
                print("push support error:", e)
        return redirect(url_for("admin_support_dialog", user_id=user_id))

    messages = SupportMessage.query.filter_by(user_id=user_id).order_by(SupportMessage.created_at).all()
    SupportMessage.query.filter_by(user_id=user_id, is_from_support=False, seen=False).update({"seen": True})
    db.session.commit()
    return render_template("admin_support_dialog.html", messages=messages, user=user)

@app.route("/admin/order/<int:oid>/archive", methods=["POST"])
@role_required("manager", "admin", "owner")
def admin_order_archive(oid):
    order = db.session.get(Order, oid)
    if order:
        order.archived = True
        db.session.commit()
    return redirect(request.referrer or url_for("admin_orders"))

@app.route("/admin/order/<int:oid>/unarchive", methods=["POST"])
@role_required("manager", "admin", "owner")
def admin_order_unarchive(oid):
    order = db.session.get(Order, oid)
    if order:
        order.archived = False
        db.session.commit()
    return redirect(request.referrer or url_for("admin_orders"))

@app.route("/admin/order/<int:oid>/status", methods=["POST"])
@role_required("manager", "admin", "owner")
def admin_order_status(oid):
    order = db.session.get(Order, oid)
    if order:
        old_status = order.status
        order.status = request.form["status"]
        if request.form.get("total"):
            order.total = float(request.form["total"])
        order.last_status_by = current_user.username
        if order.status != old_status:
            order.client_seen = False
        db.session.commit()
        if order.status == "ready" and old_status != "ready" and order.user_id:
            address = order.pickup_address or order.address or ""
            body = f"Заказ №{order.id} ожидает вас"
            if address:
                body += f" по адресу: {address}"
            try:
                send_push(order.user_id, "Заказ готов", body, url="/my-orders")
            except Exception as e:
                print("push order error:", e)
    return redirect(request.referrer or url_for("admin_orders"))

@app.route("/admin/repairs")
@role_required("master", "manager", "admin", "owner")
def admin_repairs():
    repairs = RepairOrder.query.filter_by(archived=False).order_by(RepairOrder.id.desc()).all()
    for r in repairs:
        if not r.staff_seen:
            r.staff_seen = True
    db.session.commit()
    return render_template("admin_repairs.html", repairs=repairs)

@app.route("/admin/repairs_archive")
@role_required("master", "manager", "admin", "owner")
def admin_repairs_archive():
    return render_template("admin_repairs_archive.html",
        archived=RepairOrder.query.filter_by(archived=True).order_by(RepairOrder.id.desc()).all())

@app.route("/admin/orders")
@role_required("manager", "admin", "owner")
def admin_orders():
    orders = Order.query.filter_by(archived=False).order_by(Order.id.desc()).all()
    for o in orders:
        if not o.staff_seen:
            o.staff_seen = True
    db.session.commit()
    return render_template("admin_orders.html", orders=orders)

@app.route("/admin/orders_archive")
@role_required("manager", "admin", "owner")
def admin_orders_archive():
    return render_template("admin_orders_archive.html",
        archived=Order.query.filter_by(archived=True).order_by(Order.id.desc()).all())

@app.route("/admin/products")
@admin_required
def admin_products():
    return render_template("admin_products.html",
        products=Product.query.all(), is_owner=is_owner())

@app.route("/staff")
def staff():
    if not current_user.is_authenticated:
        return render_template("staff.html")
    if session.get("app_mode") != "staff":
        flash("Войдите через приложение «Сотрудник»", "error")
        return render_template("staff.html")
    if current_user.is_admin or current_user.role in ("admin", "owner"):
        return render_template("admin.html")
    if current_user.role == "master":
        return render_template("staff_master.html")
    if current_user.role == "manager":
        return render_template("staff_manager.html")
    flash("У вас нет доступа. Установите клиентское приложение «Перезагрузка».", "error")
    return render_template("staff.html")

@app.route("/admin/clients")
@admin_required
def admin_clients():
    q = request.args.get("q", "").strip()
    query = User.query.filter_by(role="client")
    if q:
        digits = ''.join(filter(str.isdigit, q))
        if digits:
            query = query.filter(User.phone.like(f"%{digits}%"))
        else:
            query = query.filter(
                or_(
                    User.full_name.ilike(f"%{q}%"),
                    User.username.ilike(f"%{q}%")
                )
            )
    users = query.order_by(User.id.desc()).all()
    return render_template("admin_clients.html", users=users, q=q)

@app.route("/admin/staff", methods=["GET", "POST"])
@admin_required
def admin_staff():
    if request.method == "POST":
        uid = request.form.get("uid")
        role = request.form.get("role")
        try:
            user = db.session.get(User, int(uid)) if uid else None
        except Exception:
            user = None
        if not user:
            flash("Ошибка: неверные данные", "error")
            return redirect(url_for("admin_staff"))
        allowed = ("client", "master", "manager")
        if is_owner():
            allowed = ("client", "master", "manager", "admin", "owner")
        if role in allowed:
            user.role = role
            if role in ("master", "manager", "admin", "owner"):
                user.verification_status = "verified"
            db.session.commit()
            flash("Роль обновлена", "success")
        else:
            flash("Недостаточно прав для назначения этой роли", "error")
        return redirect(url_for("admin_staff"))

    users = User.query.filter(
        User.role.in_(["master", "manager", "admin", "owner"])
    ).order_by(User.id).all()
    return render_template("admin_staff.html", users=users, is_owner=is_owner())

@app.route("/admin/user/<int:uid>/reset_password", methods=["POST"])
@admin_required
def admin_reset_password(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден", "error")
        return redirect(request.referrer or url_for("admin_clients"))
    new_password = request.form.get("new_password", "").strip()
    if len(new_password) < 6:
        flash("Пароль минимум 6 символов", "error")
        return redirect(request.referrer or url_for("admin_clients"))
    user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    flash(f"Пароль пользователя {user.username} обновлён", "success")
    return redirect(request.referrer or url_for("admin_clients"))

@app.route("/admin/user/<int:uid>/toggle_block", methods=["POST"])
@admin_required
def admin_toggle_block(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден", "error")
        return redirect(request.referrer or url_for("admin_clients"))
    if user.id == current_user.id:
        flash("Нельзя заблокировать самого себя", "error")
        return redirect(request.referrer or url_for("admin_clients"))
    user.is_blocked = not user.is_blocked
    db.session.commit()
    flash(f"Пользователь {user.username} {'заблокирован' if user.is_blocked else 'разблокирован'}", "success")
    return redirect(request.referrer or url_for("admin_clients"))

with app.app_context():
    db.create_all()
    from sqlalchemy import text
    for sql in [
        "ALTER TABLE repair_orders ADD COLUMN last_status_by VARCHAR(80)",
        "ALTER TABLE orders ADD COLUMN last_status_by VARCHAR(80)",
        "ALTER TABLE products ADD COLUMN price_staff FLOAT",
        "ALTER TABLE users ADD COLUMN is_blocked BOOLEAN DEFAULT FALSE",
        "ALTER TABLE orders ADD COLUMN pickup_code VARCHAR(20)",
        "ALTER TABLE orders ADD COLUMN pickup_code_date DATE",
        "ALTER TABLE products ADD COLUMN is_defective BOOLEAN DEFAULT FALSE",
        "ALTER TABLE repair_orders ADD COLUMN staff_seen BOOLEAN DEFAULT FALSE",
        "ALTER TABLE repair_orders ADD COLUMN client_seen BOOLEAN DEFAULT TRUE",
        "ALTER TABLE orders ADD COLUMN staff_seen BOOLEAN DEFAULT FALSE",
        "ALTER TABLE orders ADD COLUMN client_seen BOOLEAN DEFAULT TRUE",
        "ALTER TABLE support_messages ADD COLUMN seen BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN email VARCHAR(120)",
        "ALTER TABLE users ADD COLUMN email_verified BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN verify_code VARCHAR(10)",
        "ALTER TABLE users ADD COLUMN code_expires TIMESTAMP",
        "ALTER TABLE users ADD COLUMN verify_channel VARCHAR(20)",
        "ALTER TABLE users ADD COLUMN verify_sent_at TIMESTAMP",
        "ALTER TABLE users ADD COLUMN telegram_id VARCHAR(40)",
        "ALTER TABLE users ADD COLUMN telegram_verified BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN verification_status VARCHAR(20) DEFAULT 'unverified'",
        "UPDATE users SET verification_status = 'verified' WHERE role IN ('master','manager','admin','owner') OR is_admin = TRUE",
    ]:
        try:
            db.session.execute(text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()
    seed_data()

if __name__ == "__main__":
    app.run(debug=True)
