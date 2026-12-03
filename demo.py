import random
from datetime import datetime, timedelta

from models import Order, OrderItem, Sale, Stock

PRODUCTS = [
    (1001, "Чехол для iPhone 15, силикон", "4780001000011", 39000),
    (1002, "Зарядное устройство 20W Type-C", "4780001000028", 89000),
    (1003, "Наушники беспроводные TWS", "4780001000035", 149000),
    (1004, "Защитное стекло Samsung A55", "4780001000042", 25000),
    (1005, "Кабель USB-C 1 м", "4780001000059", 29000),
    (1006, "Power bank 10000 mAh", "4780001000066", 219000),
    (1007, "Держатель для телефона в авто", "4780001000073", 59000),
    (1008, "Смарт-часы детские", "4780001000080", 329000),
]

COMMISSION = 0.15


class DemoClient:
    def __init__(self, seed: int | None = None):
        self.rnd = random.Random(seed)
        self.now = datetime.now
        self.stocks = {sku: self.rnd.randint(0, 40) for sku, *_ in PRODUCTS}
        self.stocks[1006] = 2
        self.stocks[1008] = 0
        self.orders: dict[str, Order] = {}
        self.sales: list[Sale] = []
        self._counter = 4100
        start = self.now() - timedelta(days=7)
        for _ in range(60):
            self._sell(start + timedelta(minutes=self.rnd.randint(0, 7 * 24 * 60)))
        for _ in range(2):
            self._new_order()

    def _pick(self):
        sku, title, barcode, price = self.rnd.choice(PRODUCTS)
        return sku, title, price, self.rnd.choice([1, 1, 1, 2, 3])

    def _sell(self, when: datetime):
        _, title, price, qty = self._pick()
        commission = int(price * qty * COMMISSION)
        self.sales.append(Sale(title, qty, price, commission, price * qty - commission, when))

    def _new_order(self) -> Order:
        self._counter += 1
        created = self.now()
        items = []
        for _ in range(self.rnd.choice([1, 1, 2])):
            sku, title, price, qty = self._pick()
            items.append(OrderItem(title, qty, price))
            self.stocks[sku] = max(0, self.stocks[sku] - qty)
        order = Order(f"DEMO-{self._counter}", "CREATED", created, created + timedelta(hours=4), items)
        self.orders[order.id] = order
        return order

    def tick(self):
        if self.rnd.random() < 0.5:
            self._new_order()

    def shop_name(self) -> str:
        return "Демо-магазин «Gadget Point»"

    def new_orders(self) -> list[Order]:
        return [o for o in self.orders.values() if o.status == "CREATED"]

    def confirm_order(self, order_id: str) -> bool:
        order = self.orders.get(order_id)
        if not order or order.status != "CREATED":
            return False
        order.status = "PACKING"
        for item in order.items:
            self.sales.append(Sale(item.title, item.quantity, item.price, int(item.price * item.quantity * COMMISSION),
                                   item.price * item.quantity - int(item.price * item.quantity * COMMISSION), self.now()))
        return True

    def stock_list(self) -> list[Stock]:
        return [Stock(sku, title, barcode, self.stocks[sku]) for sku, title, barcode, _ in PRODUCTS]

    def sales_between(self, date_from: datetime, date_to: datetime) -> list[Sale]:
        return [s for s in self.sales if date_from <= s.sold_at <= date_to]
