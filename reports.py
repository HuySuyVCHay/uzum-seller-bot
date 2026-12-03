from collections import Counter
from datetime import datetime

from models import Order, Sale, Stock


def money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " сум"


def order_text(order: Order) -> str:
    lines = [f"🆕 <b>Новый заказ {order.id}</b>", ""]
    lines += [f"• {i.title} × {i.quantity} — {money(i.price * i.quantity)}" for i in order.items]
    lines += ["", f"Сумма: <b>{money(order.total)}</b>"]
    if order.accept_until:
        left = order.accept_until - datetime.now()
        hours, minutes = divmod(max(0, int(left.total_seconds() // 60)), 60)
        lines.append(f"Подтвердить до {order.accept_until:%H:%M} (осталось {hours} ч {minutes} мин), иначе Uzum отменит заказ.")
    return "\n".join(lines)


def low_stock_text(stocks: list[Stock], threshold: int) -> str:
    low = sorted((s for s in stocks if s.amount <= threshold), key=lambda s: s.amount)
    if not low:
        return f"✅ Всех товаров больше {threshold} шт."
    lines = [f"⚠️ <b>Заканчиваются товары</b> (порог {threshold} шт.)", ""]
    lines += [f"{'🔴' if s.amount == 0 else '🟡'} {s.title} — {s.amount} шт." for s in low]
    return "\n".join(lines)


def sales_report(sales: list[Sale], title: str) -> str:
    if not sales:
        return f"📊 <b>{title}</b>\n\nПродаж нет."
    revenue = sum(s.price * s.quantity for s in sales)
    commission = sum(s.commission for s in sales)
    profit = sum(s.profit for s in sales)
    units = sum(s.quantity for s in sales)
    top = Counter()
    for s in sales:
        top[s.title] += s.quantity
    lines = [
        f"📊 <b>{title}</b>",
        "",
        f"Продано: {units} шт.",
        f"Выручка: {money(revenue)}",
        f"Комиссия Uzum: {money(commission)}",
        f"К выплате: <b>{money(profit)}</b>",
        "",
        "Топ товаров:",
    ]
    lines += [f"{n}. {name} — {qty} шт." for n, (name, qty) in enumerate(top.most_common(3), 1)]
    return "\n".join(lines)
