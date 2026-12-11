from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Login(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Register(Login):
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class CartInput(Input):
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=99)


class Quantity(Input):
    quantity: int = Field(gt=0, le=99)


class Checkout(Input):
    address: str = Field(min_length=8, max_length=300)
    phone: str = Field(pattern=r"^\+?[0-9 ()-]{9,22}$")


class ProductInput(Input):
    category_id: int = Field(gt=0)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=2, max_length=1000)
    price: int = Field(gt=0, le=10_000_000)
    image: str = Field(pattern=r"^[a-zA-Z0-9_-]+\.(jpg|jpeg|png|webp)$")
    active: bool = True


class VariantInput(Input):
    size: str = Field(min_length=1, max_length=20)
    color: str = Field(min_length=1, max_length=40)
    stock: int = Field(ge=0, le=100_000)


class StatusInput(Input):
    status: Literal["Новый", "В обработке", "Выполнен"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(ORM):
    id: int
    name: str
    email: EmailStr
    is_admin: bool


class CategoryOut(ORM):
    id: int
    name: str


class VariantOut(VariantInput):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ProductOut(ProductInput):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: CategoryOut
    variants: list[VariantOut]


class CartLine(ORM):
    id: int
    quantity: int
    variant: VariantOut
    product: ProductOut


class CartOut(BaseModel):
    items: list[CartLine]
    total: int


class OrderLine(ORM):
    name: str
    size: str
    color: str
    quantity: int
    price: int


class OrderOut(ORM):
    id: int
    user_id: int
    address: str
    phone: str
    status: str
    total: int
    created_at: datetime
    items: list[OrderLine]
