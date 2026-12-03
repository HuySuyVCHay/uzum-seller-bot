import asyncio
import logging
import os
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)
from dotenv import load_dotenv

from demo import DemoClient
from reports import low_stock_text, order_text, sales_report
from service import check_low_stock, check_new_orders, period
from storage import Storage
from uzum_api import UzumClient

load_dotenv(Path(__file__).resolve().parent / ".env")

BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_ID = int(os.environ["OWNER_ID"])
UZUM_TOKEN = os.getenv("UZUM_API_TOKEN", "").strip()
CHECK_INTERVAL_MIN = float(os.getenv("CHECK_INTERVAL_MIN", "5"))
LOW_STOCK = os.getenv("LOW_STOCK", "3")
REPORT_HOUR = int(os.getenv("REPORT_HOUR", "21"))

BTN_ORDERS = "📦 Новые заказы"
BTN_STOCK = "⚠️ Мало на складе"
BTN_REPORT = "📊 Отчёт"
BTN_LIMIT = "⚙️ Порог остатка"

client = UzumClient(UZUM_TOKEN) if UZUM_TOKEN else DemoClient()
storage = Storage()
dp = Dispatcher()
dp.message.filter(F.from_user.id == OWNER_ID)
dp.callback_query.filter(F.from_user.id == OWNER_ID)

menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text=BTN_ORDERS), KeyboardButton(text=BTN_STOCK)],
              [KeyboardButton(text=BTN_REPORT), KeyboardButton(text=BTN_LIMIT)]],
    resize_keyboard=True,
)


def threshold() -> int:
    return int(storage.get("low_stock", LOW_STOCK))


def confirm_kb(order_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить заказ", callback_data=f"confirm:{order_id}")
    ]])


def report_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Сегодня", callback_data="report:0"),
        InlineKeyboardButton(text="7 дней", callback_data="report:7"),
        InlineKeyboardButton(text="30 дней", callback_data="report:30"),
    ]])


def limit_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"{n} шт.", callback_data=f"limit:{n}") for n in (1, 3, 5, 10)
    ]])


async def build_report(days: int) -> str:
    date_from, date_to = period(days)
    sales = await asyncio.to_thread(client.sales_between, date_from, date_to)
    title = "Отчёт за сегодня" if days == 0 else f"Отчёт за {days} дней"
    return sales_report(sales, title)


@dp.message(CommandStart())
@dp.message(Command("help"))
async def start(message: Message):
    mode = "демо-режим (тестовые данные)" if isinstance(client, DemoClient) else "подключён к Uzum Seller"
    shop = await asyncio.to_thread(client.shop_name)
    await message.answer(
        f"Магазин: <b>{shop}</b>\nРежим: {mode}\n\n"
        f"Я сообщаю о новых заказах, предупреждаю, когда товар заканчивается, "
        f"и в {REPORT_HOUR}:00 присылаю отчёт о продажах за день.",
        reply_markup=menu,
    )


@dp.message(F.text == BTN_ORDERS)
async def show_orders(message: Message):
    orders = await asyncio.to_thread(client.new_orders)
    if not orders:
        await message.answer("Новых заказов нет.")
        return
    for order in orders:
        storage.mark_notified(order.id)
        await message.answer(order_text(order), reply_markup=confirm_kb(order.id))


@dp.message(F.text == BTN_STOCK)
async def show_stock(message: Message):
    stocks = await asyncio.to_thread(client.stock_list)
    await message.answer(low_stock_text(stocks, threshold()))


@dp.message(F.text == BTN_REPORT)
async def ask_report(message: Message):
    await message.answer("За какой период?", reply_markup=report_kb())


@dp.message(F.text == BTN_LIMIT)
async def ask_limit(message: Message):
    await message.answer(f"Сейчас предупреждаю, когда остаётся {threshold()} шт. и меньше. Выберите порог:",
                         reply_markup=limit_kb())


@dp.callback_query(F.data.startswith("report:"))
async def send_report(call: CallbackQuery):
    await call.message.edit_text(await build_report(int(call.data.split(":")[1])))
    await call.answer()


@dp.callback_query(F.data.startswith("limit:"))
async def set_limit(call: CallbackQuery):
    value = call.data.split(":")[1]
    storage.set("low_stock", value)
    await call.message.edit_text(f"Готово: предупреждаю, когда остаётся {value} шт. и меньше.")
    await call.answer()


@dp.callback_query(F.data.startswith("confirm:"))
async def confirm(call: CallbackQuery):
    order_id = call.data.split(":", 1)[1]
    try:
        ok = await asyncio.to_thread(client.confirm_order, order_id)
    except Exception:
        logging.exception("confirm failed")
        ok = False
    if not ok:
        await call.answer("Не получилось подтвердить. Проверьте заказ в кабинете Uzum.", show_alert=True)
        return
    await call.message.edit_text(call.message.html_text + "\n\n✅ <b>Подтверждён</b>, можно собирать.")
    await call.answer("Заказ подтверждён")


async def watch(bot: Bot):
    while True:
        try:
            await asyncio.to_thread(client.tick)
            for order in await asyncio.to_thread(check_new_orders, client, storage):
                await bot.send_message(OWNER_ID, order_text(order), reply_markup=confirm_kb(order.id))
            low = await asyncio.to_thread(check_low_stock, client, storage, threshold())
            if low:
                await bot.send_message(OWNER_ID, low_stock_text(low, threshold()))
            today = datetime.now().date().isoformat()
            if datetime.now().hour >= REPORT_HOUR and storage.get("last_report", "") != today:
                await bot.send_message(OWNER_ID, await build_report(0))
                storage.set("last_report", today)
        except Exception:
            logging.exception("watch failed")
        await asyncio.sleep(CHECK_INTERVAL_MIN * 60)


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    asyncio.create_task(watch(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
