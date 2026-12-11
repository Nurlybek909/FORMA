import getpass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from main import app, begin_write
from models import Base, User
from schemas import Register
from storage import password_hash


def main():
    name = input("Имя администратора: ")
    email = input("Электронная почта: ")
    password = getpass.getpass("Пароль (от 8 символов): ")
    if getpass.getpass("Повторите пароль: ") != password:
        raise SystemExit("Пароли различаются.")
    try:
        data = Register(name=name, email=email, password=password)
    except ValidationError as error:
        fields = ", ".join(str(item["loc"][0]) for item in error.errors())
        raise SystemExit(f"Проверьте поля: {fields}") from None
    engine = app.state.engine
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        begin_write(db)
        if db.scalar(select(User).where(User.email == data.email.casefold())):
            raise SystemExit("Эта почта уже занята. Укажите адрес для отдельного аккаунта.")
        db.add(User(name=data.name, email=data.email.casefold(), password_hash=password_hash(data.password), is_admin=True))
        db.commit()
    print("Администратор создан. Войдите через главную страницу.")


if __name__ == "__main__":
    main()
