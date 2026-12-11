import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.middleware.sessions import SessionMiddleware

from models import Base, CartItem, Category, Order, OrderItem, Product, ProductVariant, User
from schemas import (
    CartInput, CartOut, Checkout, Login, OrderOut, ProductInput, ProductOut,
    Quantity, Register, StatusInput, UserOut, VariantInput, VariantOut,
)
from storage import open_engine, password_hash, password_matches, seed_catalog

ROOT = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=ROOT / "templates")


def session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def viewer(request: Request, db: DB):
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def signed_in(user: Annotated[User | None, Depends(viewer)]):
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт")
    return user


def administrator(user: Annotated[User, Depends(signed_in)]):
    if not user.is_admin:
        raise HTTPException(403, "Требуются права администратора")
    return user


Customer = Annotated[User, Depends(signed_in)]
Admin = Annotated[User, Depends(administrator)]


def required(db, model, key):
    entity = db.get(model, key)
    if entity is None:
        raise HTTPException(404, "Запись не найдена")
    return entity


def begin_write(db):
    # SQLite reserves the writer lock before stock/cart reads.
    db.execute(text("BEGIN IMMEDIATE"))


def commit_unique(db, message):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, message) from error


def cart_rows(db, user_id):
    return db.scalars(
        select(CartItem).where(CartItem.user_id == user_id).order_by(CartItem.id)
        .options(joinedload(CartItem.variant).joinedload(ProductVariant.product))
    ).all()


def cart_state(db, user_id):
    rows = cart_rows(db, user_id)
    return {
        "items": [{"id": row.id, "quantity": row.quantity, "variant": row.variant,
                   "product": row.variant.product} for row in rows],
        "total": sum(row.quantity * row.variant.product.price for row in rows),
    }


def check_stock(variant, quantity):
    if not variant.product.active or quantity > variant.stock:
        raise HTTPException(409, "Выбранное количество недоступно")


def user_cart_item(db, user_id, item_id):
    row = db.scalar(select(CartItem).where(CartItem.id == item_id, CartItem.user_id == user_id))
    if row is None:
        raise HTTPException(404, "Позиция не найдена")
    return row


def create_app(database_url=None, seed=True):
    engine = open_engine(database_url or os.getenv("FORMA_DATABASE", f"sqlite:///{ROOT / 'forma.db'}"))

    @asynccontextmanager
    async def lifespan(app):
        Base.metadata.create_all(engine)
        if seed:
            with Session(engine) as db:
                begin_write(db)
                seed_catalog(db)
                db.commit()
        yield
        engine.dispose()

    app = FastAPI(title="FORMA · API магазина", version="1.0.0", lifespan=lifespan, docs_url=None)
    app.state.engine = engine
    app.add_middleware(SessionMiddleware, secret_key=os.getenv("FORMA_SECRET") or secrets.token_hex(32))
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/docs", include_in_schema=False)
    def docs():
        return get_swagger_ui_html(
            openapi_url=app.openapi_url, title="FORMA · Swagger UI",
            swagger_js_url="/static/swagger-ui-bundle.js",
            swagger_css_url="/static/swagger-ui.css",
            swagger_favicon_url="/static/favicon.png",
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        # Do not echo user input, which can include passwords or phone numbers.
        details = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
        return JSONResponse({"detail": details}, status_code=422)

    @app.middleware("http")
    async def protect_cookie_writes(request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origin:
            if origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Запрос с другого сайта отклонён"}, status_code=403)
        return await call_next(request)

    @app.get("/api/products", response_model=list[ProductOut], tags=["Каталог"])
    def products(
        db: DB, q: Annotated[str, Query(max_length=120)] = "",
        category: Annotated[int | None, Query(gt=0)] = None,
        size: Annotated[str, Query(max_length=20)] = "",
        color: Annotated[str, Query(max_length=40)] = "",
        min_price: Annotated[int | None, Query(ge=0)] = None,
        max_price: Annotated[int | None, Query(ge=0)] = None,
    ):
        statement = select(Product).where(Product.active).options(
            joinedload(Product.category), selectinload(Product.variants)
        )
        if q.strip():
            term = q.strip().casefold()
            statement = statement.where(or_(func.casefold(Product.name).contains(term, autoescape=True),
                                            func.casefold(Product.description).contains(term, autoescape=True)))
        if category is not None:
            statement = statement.where(Product.category_id == category)
        if min_price is not None:
            statement = statement.where(Product.price >= min_price)
        if max_price is not None:
            if min_price is not None and max_price < min_price:
                raise HTTPException(422, "Максимальная цена меньше минимальной")
            statement = statement.where(Product.price <= max_price)
        if size or color:
            conditions = [ProductVariant.stock > 0]
            if size:
                conditions.append(func.casefold(ProductVariant.size) == size.casefold())
            if color:
                conditions.append(func.casefold(ProductVariant.color) == color.casefold())
            statement = statement.where(Product.variants.any(and_(*conditions)))
        return db.scalars(statement.order_by(Product.id)).all()

    @app.post("/api/register", response_model=UserOut, status_code=201, tags=["Аккаунт"])
    def register(data: Register, db: DB):
        user = User(name=data.name, email=data.email.casefold(), password_hash=password_hash(data.password))
        db.add(user)
        commit_unique(db, "Эта почта уже зарегистрирована")
        return user

    @app.post("/api/login", response_model=UserOut, tags=["Аккаунт"])
    def login(data: Login, request: Request, db: DB):
        user = db.scalar(select(User).where(User.email == data.email.casefold()))
        if user is None or not password_matches(data.password, user.password_hash):
            raise HTTPException(401, "Неверная почта или пароль")
        request.session.clear()
        request.session["user_id"] = user.id
        return user

    @app.post("/api/logout", status_code=204, tags=["Аккаунт"])
    def logout(request: Request):
        request.session.clear()
        return Response(status_code=204)

    @app.get("/api/cart", response_model=CartOut, tags=["Корзина"])
    def read_cart(db: DB, user: Customer):
        return cart_state(db, user.id)

    @app.post("/api/cart", response_model=CartOut, tags=["Корзина"])
    def add_to_cart(data: CartInput, db: DB, user: Customer):
        begin_write(db)
        variant = required(db, ProductVariant, data.variant_id)
        row = db.scalar(select(CartItem).where(CartItem.user_id == user.id, CartItem.variant_id == variant.id))
        quantity = data.quantity + (row.quantity if row else 0)
        check_stock(variant, quantity)
        if row:
            row.quantity = quantity
        else:
            db.add(CartItem(user_id=user.id, variant_id=variant.id, quantity=quantity))
        db.commit()
        return cart_state(db, user.id)

    @app.patch("/api/cart/{item_id}", response_model=CartOut, tags=["Корзина"])
    def update_cart(item_id: int, data: Quantity, db: DB, user: Customer):
        begin_write(db)
        row = user_cart_item(db, user.id, item_id)
        check_stock(row.variant, data.quantity)
        row.quantity = data.quantity
        db.commit()
        return cart_state(db, user.id)

    @app.delete("/api/cart/{item_id}", status_code=204, tags=["Корзина"])
    def remove_from_cart(item_id: int, db: DB, user: Customer):
        begin_write(db)
        db.delete(user_cart_item(db, user.id, item_id))
        db.commit()
        return Response(status_code=204)

    @app.get("/api/orders", response_model=list[OrderOut], tags=["Заказы"])
    def orders(db: DB, user: Customer):
        return db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())
                          .options(selectinload(Order.items))).all()

    @app.post("/api/orders", response_model=OrderOut, status_code=201, tags=["Заказы"])
    def checkout(data: Checkout, db: DB, user: Customer):
        begin_write(db)
        rows = cart_rows(db, user.id)
        if not rows:
            raise HTTPException(409, "Корзина пуста")
        order = Order(user_id=user.id, address=data.address, phone=data.phone, total=0)
        for row in rows:
            variant, product = row.variant, row.variant.product
            check_stock(variant, row.quantity)
            order.items.append(OrderItem(variant_id=variant.id, name=product.name, size=variant.size,
                                         color=variant.color, quantity=row.quantity, price=product.price))
            order.total += row.quantity * product.price
            variant.stock -= row.quantity
            db.delete(row)
        db.add(order)
        db.commit()
        return order

    @app.get("/api/admin/products", response_model=list[ProductOut], tags=["Администратор"])
    def admin_products(db: DB, user: Admin):
        return db.scalars(select(Product).order_by(Product.id).options(
            joinedload(Product.category), selectinload(Product.variants))).all()

    def save_product(db, data, product):
        required(db, Category, data.category_id)
        if not (ROOT / "static" / data.image).is_file():
            raise HTTPException(422, "Изображение не найдено в папке static")
        for field, value in data.model_dump().items():
            setattr(product, field, value)
        db.add(product)
        db.commit()
        return product

    @app.post("/api/admin/products", response_model=ProductOut, status_code=201, tags=["Администратор"])
    def create_product(data: ProductInput, db: DB, user: Admin):
        return save_product(db, data, Product())

    @app.put("/api/admin/products/{product_id}", response_model=ProductOut, tags=["Администратор"])
    def edit_product(product_id: int, data: ProductInput, db: DB, user: Admin):
        begin_write(db)
        return save_product(db, data, required(db, Product, product_id))

    @app.post("/api/admin/products/{product_id}/variants", response_model=VariantOut, status_code=201,
              tags=["Администратор"])
    def create_variant(product_id: int, data: VariantInput, db: DB, user: Admin):
        required(db, Product, product_id)
        variant = ProductVariant(product_id=product_id, **data.model_dump())
        db.add(variant)
        commit_unique(db, "Вариант с таким размером и цветом уже существует")
        return variant

    @app.put("/api/admin/variants/{variant_id}", response_model=VariantOut, tags=["Администратор"])
    def edit_variant(variant_id: int, data: VariantInput, db: DB, user: Admin):
        begin_write(db)
        variant = required(db, ProductVariant, variant_id)
        for field, value in data.model_dump().items():
            setattr(variant, field, value)
        commit_unique(db, "Вариант с таким размером и цветом уже существует")
        return variant

    @app.get("/api/admin/orders", response_model=list[OrderOut], tags=["Администратор"])
    def admin_orders(db: DB, user: Admin):
        return db.scalars(select(Order).order_by(Order.id.desc()).options(selectinload(Order.items))).all()

    @app.patch("/api/admin/orders/{order_id}", response_model=OrderOut, tags=["Администратор"])
    def edit_order(order_id: int, data: StatusInput, db: DB, user: Admin):
        begin_write(db)
        order = required(db, Order, order_id)
        order.status = data.status
        db.commit()
        return order

    @app.get("/", include_in_schema=False)
    def home(request: Request, db: DB, user: Annotated[User | None, Depends(viewer)]):
        categories = db.scalars(select(Category).order_by(Category.id)).all()
        return TEMPLATES.TemplateResponse(request, "index.html", {"user": user, "categories": categories})

    @app.get("/admin", include_in_schema=False)
    def admin_page(request: Request, db: DB, user: Admin):
        categories = db.scalars(select(Category).order_by(Category.id)).all()
        return TEMPLATES.TemplateResponse(request, "admin.html", {"user": user, "categories": categories})

    return app


app = create_app()
