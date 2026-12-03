import asyncio
import html
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import requests
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           Message, ReplyKeyboardMarkup, User)
from dotenv import load_dotenv

import texts
from demo import DemoClient
from reports import low_stock_text, order_text, sales_report
from service import check_low_stock, check_new_orders, looks_like_token, period
from storage import Storage
from uzum_api import UzumClient

load_dotenv(Path(__file__).resolve().parent / ".env")

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHECK_INTERVAL_MIN = float(os.getenv("CHECK_INTERVAL_MIN", "5"))
LOW_STOCK = int(os.getenv("LOW_STOCK", "3"))
REPORT_HOUR = int(os.getenv("REPORT_HOUR", "21"))
DEMO_ACTIVE_MIN = int(os.getenv("DEMO_ACTIVE_MIN", "30"))

BTN_ORDERS = "📦 Новые заказы"
BTN_STOCK = "⚠️ Мало на складе"
BTN_REPORT = "📊 Отчёт"
BTN_LIMIT = "⚙️ Порог остатка"
BTN_SHOP = "🏪 Мой магазин"
BTN_HELP = "ℹ️ Помощь"
MENU_BUTTONS = {BTN_ORDERS, BTN_STOCK, BTN_REPORT, BTN_LIMIT, BTN_SHOP, BTN_HELP}

storage = Storage()
clients: dict[int, object] = {}
last_seen: dict[int, datetime] = {}
awaiting_token: set[int] = set()
dp = Dispatcher()

menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text=BTN_ORDERS), KeyboardButton(text=BTN_STOCK)],
              [KeyboardButton(text=BTN_REPORT), KeyboardButton(text=BTN_LIMIT)],
              [KeyboardButton(text=BTN_SHOP), KeyboardButton(text=BTN_HELP)]],
    resize_keyboard=True,
    input_field_placeholder="Выберите действие",
)


def get_client(user_id: int):
    if user_id not in clients:
        user = storage.user(user_id)
        clients[user_id] = UzumClient(user["token"]) if user and user["token"] else DemoClient()
    return clients[user_id]


def is_demo(user_id: int) -> bool:
    return isinstance(get_client(user_id), DemoClient)


def threshold(user_id: int) -> int:
    user = storage.user(user_id)
    return user["low_stock"] if user else LOW_STOCK


def inline(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in rows
    ])


def confirm_kb(order_id: str) -> InlineKeyboardMarkup:
    return inline([("✅ Подтвердить заказ", f"confirm:{order_id}")])


def api_error(exc: Exception) -> str:
    if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code in (401, 403):
        return "Uzum не принял токен. Подключите магазин заново: «🏪 Мой магазин»."
    return "Uzum сейчас не отвечает. Попробуйте через пару минут."


async def call(user_id: int, method: str, *args):
    return await asyncio.to_thread(getattr(get_client(user_id), method), *args)


async def register(user: User, bot: Bot):
    last_seen[user.id] = datetime.now()
    if storage.add_user(user.id, user.full_name, LOW_STOCK) and ADMIN_ID and user.id != ADMIN_ID:
        username = f" @{user.username}" if user.username else ""
        try:
            await bot.send_message(ADMIN_ID, f"👤 Новый пользователь: {html.escape(user.full_name)}{username}")
        except Exception:
            logging.exception("admin notify failed")


@dp.message.outer_middleware()
async def track_message(handler, event: Message, data):
    if event.from_user:
        await register(event.from_user, event.bot)
    return await handler(event, data)


@dp.callback_query.outer_middleware()
async def track_callback(handler, event: CallbackQuery, data):
    await register(event.from_user, event.bot)
    return await handler(event, data)


async def build_report(user_id: int, days: int) -> str:
    date_from, date_to = period(days)
    sales = await call(user_id, "sales_between", date_from, date_to)
    title = "Отчёт за сегодня" if days == 0 else f"Отчёт за {days} дней"
    return sales_report(sales, title)


@dp.message(CommandStart())
async def start(message: Message):
    user_id = message.from_user.id
    awaiting_token.discard(user_id)
    name = html.escape(message.from_user.first_name)
    if is_demo(user_id):
        text = texts.WELCOME_DEMO.format(name=name, hour=REPORT_HOUR)
        asyncio.create_task(first_demo_check(message.bot, user_id))
    else:
        shop = html.escape(await call(user_id, "shop_name"))
        text = texts.WELCOME_CONNECTED.format(name=name, shop=shop, hour=REPORT_HOUR)
    await message.answer(text, reply_markup=menu)


@dp.message(Command("help"))
@dp.message(F.text == BTN_HELP)
async def show_help(message: Message):
    awaiting_token.discard(message.from_user.id)
    await message.answer(texts.HELP, reply_markup=menu)


@dp.message(Command("stats"), F.from_user.id == ADMIN_ID)
async def stats(message: Message):
    total, connected = storage.count_users()
    await message.answer(f"Пользователей: {total}\nПодключили магазин: {connected}")


@dp.message(F.text == BTN_ORDERS)
async def show_orders(message: Message):
    user_id = message.from_user.id
    awaiting_token.discard(user_id)
    try:
        orders = await call(user_id, "new_orders")
    except Exception as exc:
        await message.answer(api_error(exc))
        return
    if not orders:
        await message.answer("Новых заказов нет. Как только появится — сразу пришлю.")
        return
    for order in orders:
        storage.mark_notified(user_id, order.id)
        await message.answer(order_text(order), reply_markup=confirm_kb(order.id))


@dp.message(F.text == BTN_STOCK)
async def show_stock(message: Message):
    user_id = message.from_user.id
    awaiting_token.discard(user_id)
    try:
        stocks = await call(user_id, "stock_list")
    except Exception as exc:
        await message.answer(api_error(exc))
        return
    await message.answer(low_stock_text(stocks, threshold(user_id)))


@dp.message(F.text == BTN_REPORT)
async def ask_report(message: Message):
    awaiting_token.discard(message.from_user.id)
    await message.answer("За какой период?",
                         reply_markup=inline([("Сегодня", "report:0"), ("7 дней", "report:7"), ("30 дней", "report:30")]))


@dp.message(F.text == BTN_LIMIT)
async def ask_limit(message: Message):
    user_id = message.from_user.id
    awaiting_token.discard(user_id)
    await message.answer(f"Сейчас предупреждаю, когда остаётся {threshold(user_id)} шт. и меньше. Выберите порог:",
                         reply_markup=inline([(f"{n} шт.", f"limit:{n}") for n in (1, 3, 5, 10)]))


@dp.message(F.text == BTN_SHOP)
async def shop(message: Message):
    user_id = message.from_user.id
    if is_demo(user_id):
        awaiting_token.add(user_id)
        await message.answer(texts.CONNECT, reply_markup=inline([("Отмена", "cancel")]))
        return
    try:
        name = html.escape(await call(user_id, "shop_name"))
    except Exception as exc:
        await message.answer(api_error(exc), reply_markup=inline([("🔌 Отключить магазин", "disconnect")]))
        return
    await message.answer(f"🏪 Подключён магазин <b>{name}</b>.",
                         reply_markup=inline([("🔌 Отключить магазин", "disconnect")]))


@dp.message(F.text, F.func(lambda m: m.from_user.id in awaiting_token))
async def receive_token(message: Message):
    user_id = message.from_user.id
    token = message.text.strip()
    try:
        await message.delete()
    except Exception:
        pass
    if not looks_like_token(token):
        await message.answer("Это не похоже на токен. Скопируйте его целиком из кабинета продавца и отправьте ещё раз.",
                             reply_markup=inline([("Отмена", "cancel")]))
        return
    waiting = await message.answer("Проверяю токен…")
    client = UzumClient(token)
    try:
        shops = await asyncio.to_thread(client.shops)
    except Exception as exc:
        logging.warning("token check failed: %s", exc)
        shops = []
    if not shops:
        await waiting.edit_text("Uzum не принял этот токен. Проверьте, что скопировали его полностью, и отправьте ещё раз.",
                                reply_markup=inline([("Отмена", "cancel")]))
        return
    awaiting_token.discard(user_id)
    clients[user_id] = client
    storage.update(user_id, token=token, last_report=datetime.now().date().isoformat())
    storage.reset_tracking(user_id)
    await waiting.edit_text(f"✅ Магазин <b>{html.escape(client.shop_name())}</b> подключён!\n\n"
                            f"Теперь присылаю ваши настоящие заказы и остатки, а в {REPORT_HOUR}:00 — отчёт за день.")


@dp.message(~F.text.in_(MENU_BUTTONS))
async def unknown(message: Message):
    await message.answer("Выберите действие кнопкой внизу 👇", reply_markup=menu)


@dp.callback_query(F.data == "cancel")
async def cancel(cb: CallbackQuery):
    awaiting_token.discard(cb.from_user.id)
    await cb.message.edit_text("Хорошо, продолжаем на демо-магазине.")
    await cb.answer()


@dp.callback_query(F.data == "disconnect")
async def disconnect(cb: CallbackQuery):
    user_id = cb.from_user.id
    storage.update(user_id, token=None)
    storage.reset_tracking(user_id)
    clients[user_id] = DemoClient()
    await cb.message.edit_text("Магазин отключён, токен удалён. Подключить снова — «🏪 Мой магазин».")
    await cb.answer()


@dp.callback_query(F.data.startswith("report:"))
async def send_report(cb: CallbackQuery):
    try:
        text = await build_report(cb.from_user.id, int(cb.data.split(":")[1]))
    except Exception as exc:
        text = api_error(exc)
    await cb.message.edit_text(text)
    await cb.answer()


@dp.callback_query(F.data.startswith("limit:"))
async def set_limit(cb: CallbackQuery):
    value = int(cb.data.split(":")[1])
    storage.update(cb.from_user.id, low_stock=value)
    await cb.message.edit_text(f"Готово: предупреждаю, когда остаётся {value} шт. и меньше.")
    await cb.answer()


@dp.callback_query(F.data.startswith("confirm:"))
async def confirm(cb: CallbackQuery):
    order_id = cb.data.split(":", 1)[1]
    try:
        ok = await call(cb.from_user.id, "confirm_order", order_id)
    except Exception:
        logging.exception("confirm failed")
        ok = False
    if not ok:
        await cb.answer("Не получилось подтвердить. Возможно, заказ уже подтверждён или отменён.", show_alert=True)
        return
    await cb.message.edit_text(cb.message.html_text + "\n\n✅ <b>Подтверждён</b>, можно собирать.")
    await cb.answer("Заказ подтверждён")


def users_to_check(now: datetime) -> set[int]:
    active_demo = {uid for uid, seen in last_seen.items() if now - seen < timedelta(minutes=DEMO_ACTIVE_MIN)}
    return set(storage.connected_users()) | active_demo


async def check_user(bot: Bot, user_id: int, now: datetime):
    demo = is_demo(user_id)
    if demo:
        await call(user_id, "tick")
    client = get_client(user_id)
    for order in await asyncio.to_thread(check_new_orders, client, storage, user_id):
        await bot.send_message(user_id, order_text(order), reply_markup=confirm_kb(order.id))
    limit = threshold(user_id)
    low = await asyncio.to_thread(check_low_stock, client, storage, user_id, limit)
    if low:
        await bot.send_message(user_id, low_stock_text(low, limit))
    today = now.date().isoformat()
    if not demo and now.hour >= REPORT_HOUR and storage.user(user_id)["last_report"] != today:
        await bot.send_message(user_id, await build_report(user_id, 0))
        storage.update(user_id, last_report=today)


async def first_demo_check(bot: Bot, user_id: int):
    await asyncio.sleep(5)
    try:
        await check_user(bot, user_id, datetime.now())
    except Exception:
        logging.exception("first demo check failed")


async def watch(bot: Bot):
    while True:
        now = datetime.now()
        for user_id in users_to_check(now):
            try:
                await check_user(bot, user_id, now)
            except TelegramForbiddenError:
                last_seen.pop(user_id, None)
            except Exception:
                logging.exception("check failed for %s", user_id)
        await asyncio.sleep(CHECK_INTERVAL_MIN * 60)


async def setup_profile(bot: Bot):
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="help", description="Что умеет бот"),
    ])
    await bot.set_my_short_description(texts.SHORT_DESCRIPTION)
    await bot.set_my_description(texts.DESCRIPTION)


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    await setup_profile(bot)
    asyncio.create_task(watch(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
