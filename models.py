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
    role = db.Column(db.String(20), default="client")
    phone = db.Column(db.String(20))
    full_name = db.Column(db.String(120))
    birth_date = db.Column(db.Date)
    avatar = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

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

class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(60))
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, default=0)
    image_url = db.Column(db.String(255))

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
    status = db.Column(db.String(30), default="new")
    archived = db.Column(db.Boolean, default=False)

    # Получение
    delivery_method = db.Column(db.String(20), default="pickup")  # pickup / delivery
    pickup_address = db.Column(db.String(255))                     # адрес самовывоза
    address = db.Column(db.String(255))                            # адрес доставки
    full_name = db.Column(db.String(120))                          # ФИО
    phone = db.Column(db.String(20))                               # телефон

    # Оплата
    payment_method = db.Column(db.String(20), default="cash")     # online / cash / card
    cash_payment = db.Column(db.String(20))                       # cash / card (при получении)
    need_change = db.Column(db.Boolean, default=False)
    change_from = db.Column(db.Float)                             # с какой купюры

    last_status_by = db.Column(db.String(80))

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

    user = db.relationship("User")
