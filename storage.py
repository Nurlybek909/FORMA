import hashlib
import hmac
import secrets

from sqlalchemy import create_engine, event, select

from models import Category, Product, ProductVariant


def open_engine(url):
    engine = create_engine(url, connect_args={"timeout": 10})

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("casefold", 1, str.casefold, deterministic=True)

    return engine


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"{salt}:{digest.hex()}"


def password_matches(password, stored):
    return hmac.compare_digest(password_hash(password, stored.split(":")[0]), stored)


def seed_catalog(db):
    categories = {
        category.name: category
        for category in db.scalars(select(Category)).all()
    }
    for name in ("Одежда", "Аксессуары"):
        categories.setdefault(name, Category(name=name))
    db.add_all(categories.values())
    db.flush()

    clothing, accessories = categories["Одежда"], categories["Аксессуары"]
    examples = [
        ("Футболка Everyday", "Мягкий хлопок и свободная посадка.", 7900, "tee.jpg", clothing, "Белый"),
        ("Футболка City", "Плотный хлопок и лаконичный городской силуэт.", 8900, "tee-city.jpg", clothing, "Чёрный"),
        ("Футболка Sunday", "Мягкая базовая футболка свободного кроя.", 8400, "tee-sunday.jpg", clothing, "Бежевый"),
        ("Футболка Line", "Минималистичная футболка с контрастной отделкой.", 9200, "tee-line.jpg", clothing, "Синий"),
        ("Футболка Soft", "Лёгкая футболка из приятного к телу хлопка.", 7600, "tee-soft.jpg", clothing, "Розовый"),
        ("Футболка Graphic", "Футболка с выразительным авторским принтом.", 9900, "tee-graphic.jpg", clothing, "Зелёный"),
        ("Джинсы Straight", "Прямой крой из плотного денима.", 18900, "denim.jpg", clothing, "Синий"),
        ("Джинсы Wide", "Свободные джинсы с высокой посадкой.", 21900, "denim-wide.jpg", clothing, "Голубой"),
        ("Кеды Court", "Лёгкие кеды для городских прогулок.", 21900, "shoes.jpg", clothing, "Красный"),
        ("Кеды Classic", "Универсальные кеды для повседневных образов.", 19900, "shoes-classic.jpg", clothing, "Белый"),
        ("Часы Classic", "Лаконичный циферблат на каждый день.", 24500, "watch.jpg", accessories, "Чёрный"),
        ("Часы Minimal", "Минималистичные часы с тонким корпусом.", 28900, "watch-minimal.jpg", accessories, "Серебристый"),
        ("Часы Weekend", "Повседневные часы с выразительным ремешком.", 26500, "watch-weekend.jpg", accessories, "Коричневый"),
        ("Очки Studio", "Солнцезащитные очки с выразительной оправой.", 11900, "glasses.jpg", accessories, "Чёрный"),
        ("Очки Riviera", "Лёгкая оправа для солнечных городских дней.", 13900, "glasses-riviera.jpg", accessories, "Черепаховый"),
        ("Очки Modern", "Современная геометричная оправа.", 12900, "glasses-modern.jpg", accessories, "Золотистый"),
        ("Сумка Daily", "Компактная сумка для повседневных вещей.", 14900, "bag.jpg", accessories, "Коричневый"),
        ("Сумка Shopper", "Вместительная сумка для дел и прогулок.", 16900, "bag-shopper.jpg", accessories, "Чёрный"),
        ("Сумка Mini", "Компактная сумка через плечо.", 12900, "bag-mini.jpg", accessories, "Бежевый"),
    ]
    existing = set(db.scalars(select(Product.name)).all())
    for name, description, price, image, category, color in examples:
        if name in existing:
            continue
        if image.startswith("denim"):
            sizes = ("S", "M", "L", "XL")
        elif image.startswith("shoes"):
            sizes = ("36", "38", "40", "42")
        else:
            sizes = ("S", "M", "L") if category is clothing else ("ONE",)
        db.add(Product(name=name, description=description, price=price, image=image, category=category,
                       variants=[ProductVariant(size=size, color=color, stock=8) for size in sizes]))
