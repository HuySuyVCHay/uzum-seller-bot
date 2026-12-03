from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class OrderItem:
    title: str
    quantity: int
    price: int


@dataclass
class Order:
    id: str
    status: str
    created_at: datetime
    accept_until: datetime | None
    items: list[OrderItem] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(i.price * i.quantity for i in self.items)


@dataclass
class Stock:
    sku_id: int
    title: str
    barcode: str
    amount: int


@dataclass
class Sale:
    title: str
    quantity: int
    price: int
    commission: int
    profit: int
    sold_at: datetime
