from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    is_blocked = db.Column(db.Boolean, default=False)
    role = db.Column(db.String(20), default="client")  # client / master / manager / admin / owner
    phone = db.Column(db.String(20))
    full_name = db.Column(db.String(120))
    birth_date = db.Column(db.Date)
    avatar = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # === Верификация (Этап 2) ===
    email = db.Column(db.String(120))
    email_verified = db.Column(db.Boolean, default=False)
    verify_code = db.Column(db.String(10))
    code_expires = db.Column(db.DateTime)
    verify_channel = db.Column(db.String(20))  # email / telegram / sms
    verify_sent_at = db.Column(db.DateTime)
    telegram_id = db.Column(db.String(40))
    telegram_verified = db.Column(db.Boolean, default=False)
    # unverified / pending / verified / manual_review
    verification_status = db.Column(db.String(20), default="unverified")

class RepairOrder(db.Model):
    __tablename__ = "repair_orders"
    id = db.Column(db.Integer, primary_key=True)
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    device = db.Column(db.String(120), nullable=False)
    problem = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default="new")
    price = db.Column(db.Float, default=0.0)
    archived = db.Column(db.Boolean, default=False)
    last_status_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    staff_seen = db.Column(db.Boolean, default=False)
    client_seen = db.Column(db.Boolean, default=True)

class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(60))
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    price_staff = db.Column(db.Float)
    stock = db.Column(db.Integer, default=0)
    image_url = db.Column(db.String(255))
    is_defective = db.Column(db.Boolean, default=False)

class CartItem(db.Model):
    __tablename__ = "cart_items"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"))
    quantity = db.Column(db.Integer, default=1)
    product = db.relationship("Product")

class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    total = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(30), default="new")  # new / ready / issued
    archived = db.Column(db.Boolean, default=False)

    delivery_method = db.Column(db.String(20), default="pickup")
    pickup_address = db.Column(db.String(255))
    address = db.Column(db.String(255))
    full_name = db.Column(db.String(120))
    phone = db.Column(db.String(20))

    payment_method = db.Column(db.String(20), default="cash")
    cash_payment = db.Column(db.String(20))
    need_change = db.Column(db.Boolean, default=False)
    change_from = db.Column(db.Float)

    last_status_by = db.Column(db.String(80))

    pickup_code = db.Column(db.String(20))
    pickup_code_date = db.Column(db.Date)

    staff_seen = db.Column(db.Boolean, default=False)
    client_seen = db.Column(db.Boolean, default=True)

    items = db.relationship("OrderItem", backref="order", lazy=True)

class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"))
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"))
    quantity = db.Column(db.Integer)
    price = db.Column(db.Float)
    product = db.relationship("Product")

class SupportMessage(db.Model):
    __tablename__ = "support_messages"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    is_from_support = db.Column(db.Boolean, default=False)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    seen = db.Column(db.Boolean, default=False)

    user = db.relationship("User")

class PushToken(db.Model):
    __tablename__ = "push_tokens"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    token = db.Column(db.String(512), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
