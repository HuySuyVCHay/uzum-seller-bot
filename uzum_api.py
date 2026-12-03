from datetime import datetime

import requests

from models import Order, OrderItem, Sale, Stock

BASE_URL = "https://api-seller.uzum.uz/api/seller-openapi"


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def _dt(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


def _payload(data):
    if isinstance(data, dict) and "payload" in data:
        return data["payload"]
    return data


def _list(data, *keys):
    data = _payload(data)
    if isinstance(data, list):
        return data
    for key in keys:
        if isinstance(data, dict) and isinstance(data.get(key), list):
            return data[key]
    return []


class UzumClient:
    def __init__(self, token: str, timeout: int = 20):
        self.session = requests.Session()
        self.session.headers.update({"Authorization": token, "Accept": "application/json"})
        self.timeout = timeout
        self._shops = None

    def _get(self, path: str, **params):
        params = {k: v for k, v in params.items() if v is not None}
        response = self.session.get(BASE_URL + path, params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def _post(self, path: str, json=None):
        response = self.session.post(BASE_URL + path, json=json, timeout=self.timeout)
        response.raise_for_status()
        return response.json() if response.content else {}

    def shops(self) -> list[dict]:
        if self._shops is None:
            self._shops = _list(self._get("/v1/shops"), "shops", "items")
        return self._shops

    def shop_ids(self) -> list[int]:
        return [s.get("id") or s.get("shopId") for s in self.shops()]

    def shop_name(self) -> str:
        names = [s.get("name") or s.get("shopTitle") or str(s.get("id")) for s in self.shops()]
        return ", ".join(names) or "Магазин Uzum"

    def new_orders(self) -> list[Order]:
        rows = _list(self._get("/v2/fbs/orders", shopIds=self.shop_ids(), status="CREATED", page=0, size=50), "orders", "items")
        return [self._order(r) for r in rows]

    def _order(self, row: dict) -> Order:
        items = []
        for item in row.get("orderItems") or row.get("items") or []:
            items.append(OrderItem(
                item.get("skuTitle") or item.get("productTitle") or item.get("title") or "Товар",
                int(item.get("amount") or item.get("quantity") or 1),
                int(item.get("sellerPrice") or item.get("price") or 0),
            ))
        return Order(
            str(row.get("id")),
            row.get("status", "CREATED"),
            _dt(row.get("dateCreated") or row.get("createdAt")) or datetime.now(),
            _dt(row.get("acceptUntil")),
            items,
        )

    def confirm_order(self, order_id: str) -> bool:
        self._post(f"/v1/fbs/order/{order_id}/confirm")
        return True

    def stock_list(self) -> list[Stock]:
        result, cursor = [], 0
        while True:
            rows = _list(self._get("/v3/fbs/sku/stocks", skuIdFrom=cursor, size=100), "skuAmountList", "items")
            if not rows:
                return result
            for r in rows:
                result.append(Stock(
                    int(r.get("skuId")),
                    r.get("skuTitle") or r.get("productTitle") or r.get("title") or str(r.get("skuId")),
                    str(r.get("barcode", "")),
                    int(r.get("amount") or 0),
                ))
            cursor = int(rows[-1].get("skuId"))
            if len(rows) < 100:
                return result

    def sales_between(self, date_from: datetime, date_to: datetime) -> list[Sale]:
        result, page = [], 0
        while True:
            rows = _list(self._get("/v1/finance/orders", shopIds=self.shop_ids(), dateFrom=_ms(date_from),
                                   dateTo=_ms(date_to), page=page, size=100), "orderItems", "items")
            for r in rows:
                qty = int(r.get("amount") or r.get("quantity") or 1)
                price = int(r.get("sellPrice") or r.get("sellerPrice") or r.get("price") or 0)
                commission = int(r.get("commission") or 0)
                profit = int(r.get("sellerProfit") or price * qty - commission)
                result.append(Sale(r.get("skuTitle") or r.get("productTitle") or "Товар", qty, price, commission, profit,
                                   _dt(r.get("date") or r.get("dateCreated")) or date_to))
            if len(rows) < 100:
                return result
            page += 1

    def tick(self):
        pass
