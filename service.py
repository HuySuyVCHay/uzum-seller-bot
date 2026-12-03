from datetime import datetime, timedelta

from models import Order, Stock
from storage import Storage


def check_new_orders(client, storage: Storage) -> list[Order]:
    fresh = [o for o in client.new_orders() if not storage.is_notified(o.id)]
    for order in fresh:
        storage.mark_notified(order.id)
    return fresh


def check_low_stock(client, storage: Storage, threshold: int) -> list[Stock]:
    stocks = client.stock_list()
    low = {s.sku_id for s in stocks if s.amount <= threshold}
    new = low - storage.alerted_skus()
    storage.set_alerted(low)
    return [s for s in stocks if s.sku_id in new]


def period(days: int, now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or datetime.now()
    if days == 0:
        return now.replace(hour=0, minute=0, second=0, microsecond=0), now
    return now - timedelta(days=days), now
