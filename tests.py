import unittest
from datetime import datetime, timedelta

from demo import DemoClient
from reports import low_stock_text, money, order_text, sales_report
from service import check_low_stock, check_new_orders, period
from storage import Storage


class BotLogicTest(unittest.TestCase):
    def setUp(self):
        self.client = DemoClient(seed=1)
        self.storage = Storage(":memory:")

    def test_money(self):
        self.assertEqual(money(1234000), "1 234 000 сум")

    def test_new_orders_notified_once(self):
        first = check_new_orders(self.client, self.storage)
        self.assertEqual(len(first), 2)
        self.assertEqual(check_new_orders(self.client, self.storage), [])

    def test_confirm_moves_order_to_sales(self):
        order = self.client.new_orders()[0]
        before = len(self.client.sales)
        self.assertTrue(self.client.confirm_order(order.id))
        self.assertFalse(self.client.confirm_order(order.id))
        self.assertEqual(len(self.client.sales), before + len(order.items))
        self.assertNotIn(order, self.client.new_orders())

    def test_low_stock_alert_once(self):
        low = check_low_stock(self.client, self.storage, 3)
        self.assertIn(1008, {s.sku_id for s in low})
        self.assertEqual(check_low_stock(self.client, self.storage, 3), [])

    def test_low_stock_alert_again_after_restock(self):
        check_low_stock(self.client, self.storage, 3)
        self.client.stocks[1008] = 50
        check_low_stock(self.client, self.storage, 3)
        self.client.stocks[1008] = 1
        self.assertEqual([s.sku_id for s in check_low_stock(self.client, self.storage, 3)], [1008])

    def test_report_totals(self):
        date_from, date_to = period(7)
        sales = self.client.sales_between(date_from, date_to)
        text = sales_report(sales, "Отчёт")
        profit = sum(s.profit for s in sales)
        self.assertIn(money(profit), text)
        self.assertIn("Топ товаров", text)

    def test_empty_report(self):
        self.assertIn("Продаж нет", sales_report([], "Отчёт"))

    def test_period_today_starts_at_midnight(self):
        now = datetime(2026, 12, 3, 15, 30)
        self.assertEqual(period(0, now), (datetime(2026, 12, 3), now))
        self.assertEqual(period(7, now)[0], now - timedelta(days=7))

    def test_texts(self):
        order = self.client.new_orders()[0]
        self.assertIn(order.id, order_text(order))
        self.assertIn("Смарт-часы детские — 0 шт.", low_stock_text(self.client.stock_list(), 3))


if __name__ == "__main__":
    unittest.main()
