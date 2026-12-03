from datetime import datetime, timedelta

from models import Order, Stock
from storage import Storage


def check_new_orders(client, storage: Storage, user_id: int) -> list[Order]:
    fresh = [o for o in client.new_orders() if not storage.is_notified(user_id, o.id)]
    for order in fresh:
        storage.mark_notified(user_id, order.id)
    return fresh


def check_low_stock(client, storage: Storage, user_id: int, threshold: int) -> list[Stock]:
    stocks = client.stock_list()
    low = {s.sku_id for s in stocks if s.amount <= threshold}
    new = low - storage.alerted_skus(user_id)
    storage.set_alerted(user_id, low)
    return [s for s in stocks if s.sku_id in new]


def period(days: int, now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or datetime.now()
    if days == 0:
        return now.replace(hour=0, minute=0, second=0, microsecond=0), now
    return now - timedelta(days=days), now


def looks_like_token(text: str) -> bool:
    return 20 <= len(text) <= 300 and " " not in text and "\n" not in text
