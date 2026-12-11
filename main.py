import asyncio
import html
import logging
import os

from aiohttp import web
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

import collector
import db

load_dotenv()
logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
WEBHOOK_PATH = "/telegram/webhook"

PAGE = 8          # кнопок на странице выбора
RES_PAGE = 10     # результатов на странице

STEPS = ["model", "backdrop", "symbol"]
STEP_TITLE = {"model": "модель", "backdrop": "фон", "symbol": "узор"}

dp = Dispatcher()
user_search: dict[int, dict] = {}
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


# ---------- вспомогательное ----------
def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def btn(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


async def edit(cb: CallbackQuery, text: str, markup):
    try:
        await cb.message.edit_text(
            text, reply_markup=markup, link_preview_options=NO_PREVIEW
        )
    except TelegramBadRequest:
        pass
    await cb.answer()


def filters_text(st) -> str:
    lines = [f"🎁 <b>{html.escape(st['gift'])}</b>"]
    for s in STEPS:
        v = st.get(s)
        if v:
            lines.append(f"{STEP_TITLE[s].capitalize()}: {html.escape(v)}")
    return "\n".join(lines)


def main_menu():
    return kb([[btn("🎁 Выбрать подарок", "gifts")],
               [btn("ℹ️ О боте", "about")]])


# ---------- команды ----------
@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🎁 Добро пожаловать в Gift Hunter!\n\n"
        "Ищу коллекционные подарки по модели, фону и узору "
        "и показываю владельцев с публичным юзернеймом.",
        reply_markup=main_menu(),
    )


@dp.message(Command("hide"))
async def hide_me(message: Message):
    if not message.from_user.username:
        await message.answer("У вас нет юзернейма, в выдаче вас и так не будет.")
        return
    await db.hide(message.from_user.username)
    await message.answer("Готово, ваш юзернейм скрыт из результатов. Вернуть: /unhide")


@dp.message(Command("unhide"))
async def unhide_me(message: Message):
    if message.from_user.username:
        await db.unhide(message.from_user.username)
    await message.answer("Ок, ваш юзернейм снова может появляться в результатах.")


@dp.message(Command("addgift"))
async def add_gift(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer(
            "Формат: /addgift Slug\n"
            "Slug берётся из ссылки t.me/nft/<Slug>-1, например PlushPepe"
        )
        return
    await db.add_tracked(parts[1])
    await message.answer(f"Добавил {parts[1]}, сборщик начнёт с номера 1.")


@dp.message(Command("stats"))
async def stats(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    s = await db.stats()
    await message.answer(
        f"В базе подарков: {s['total']}\nИз них с публичным владельцем: {s['with_owner']}"
    )


# ---------- каталог ----------
@dp.callback_query(F.data == "gifts")
async def show_gifts(cb: CallbackQuery):
    gifts = await db.list_gifts()
    if not gifts:
        await edit(
            cb,
            "Каталог пока пуст. Администратор может добавить подарки командой /addgift.",
            main_menu(),
        )
        return
    st = user_search.setdefault(cb.from_user.id, {})
    st["catalog"] = [g[0] for g in gifts]
    rows = [[btn(f"🎁 {n} ({c})", f"g:{i}")] for i, (n, c) in enumerate(gifts)]
    rows.append([btn("⬅️ Меню", "menu")])
    await edit(cb, "Выбери подарок:", kb(rows))


@dp.callback_query(F.data == "menu")
async def menu(cb: CallbackQuery):
    await edit(cb, "Выбери действие:", main_menu())


@dp.callback_query(F.data == "about")
async def about(cb: CallbackQuery):
    await edit(
        cb,
        "🎁 Gift Hunter\n\nПоиск по модели, фону и узору. Показываются только "
        "публичные данные. Хотите убрать себя из выдачи: /hide",
        main_menu(),
    )


@dp.callback_query(F.data.startswith("g:"))
async def choose_gift(cb: CallbackQuery):
    st = user_search.get(cb.from_user.id)
    try:
        gift = st["catalog"][int(cb.data.split(":")[1])]
    except (TypeError, KeyError, ValueError, IndexError):
        await cb.answer("Откройте каталог заново", show_alert=True)
        return
    user_search[cb.from_user.id] = {"gift": gift, "catalog": st["catalog"]}
    await show_step(cb, 0, 0)


# ---------- шаги фильтров ----------
async def show_step(cb: CallbackQuery, step_i: int, page: int):
    st = user_search.get(cb.from_user.id)
    if not st or "gift" not in st:
        await cb.answer("Откройте каталог заново", show_alert=True)
        return
    step = STEPS[step_i]
    filt = {s: st.get(s) for s in STEPS[:step_i]}
    items, total = await db.distinct(st["gift"], step, filt, PAGE, page * PAGE)
    st["opts"] = [v for v, _ in items]
    st["step_i"] = step_i

    rows = [[btn(f"{v} ({c})", f"p:{step_i}:{i}")] for i, (v, c) in enumerate(items)]
    nav = []
    if page > 0:
        nav.append(btn("◀️", f"s:{step_i}:{page - 1}"))
    if (page + 1) * PAGE < total:
        nav.append(btn("▶️", f"s:{step_i}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([btn("➡️ Любой(ая)", f"a:{step_i}")])
    rows.append([btn("⬅️ Назад", "back")])
    await edit(
        cb,
        f"{filters_text(st)}\n\nВыбери {STEP_TITLE[step]}:",
        kb(rows),
    )


@dp.callback_query(F.data.startswith("s:"))
async def step_page(cb: CallbackQuery):
    _, i, p = cb.data.split(":")
    await show_step(cb, int(i), int(p))


@dp.callback_query(F.data.startswith("p:"))
async def pick(cb: CallbackQuery):
    st = user_search.get(cb.from_user.id)
    _, i, k = cb.data.split(":")
    i, k = int(i), int(k)
    try:
        st[STEPS[i]] = st["opts"][k]
    except (TypeError, KeyError, IndexError):
        await cb.answer("Список устарел, откройте заново", show_alert=True)
        return
    await advance(cb, i)


@dp.callback_query(F.data.startswith("a:"))
async def any_value(cb: CallbackQuery):
    st = user_search.get(cb.from_user.id)
    i = int(cb.data.split(":")[1])
    if st:
        st[STEPS[i]] = None
    await advance(cb, i)


async def advance(cb: CallbackQuery, i: int):
    if i + 1 < len(STEPS):
        await show_step(cb, i + 1, 0)
    else:
        await show_results(cb, 0)


@dp.callback_query(F.data == "back")
async def back(cb: CallbackQuery):
    st = user_search.get(cb.from_user.id)
    if not st or "step_i" not in st or st["step_i"] == 0:
        await show_gifts(cb)
        return
    i = st["step_i"] - 1
    st[STEPS[i]] = None
    await show_step(cb, i, 0)


# ---------- результаты ----------
async def show_results(cb: CallbackQuery, page: int):
    st = user_search.get(cb.from_user.id)
    if not st or "gift" not in st:
        await cb.answer("Откройте каталог заново", show_alert=True)
        return
    st["step_i"] = len(STEPS)
    filt = {s: st.get(s) for s in STEPS}
    rows, total = await db.search(st["gift"], filt, RES_PAGE, page * RES_PAGE)

    if not rows:
        body = "Ничего не найдено. Попробуйте ослабить фильтры."
    else:
        lines = []
        for r in rows:
            link = f"https://t.me/nft/{st['gift']}-{r['num']}"
            lines.append(
                f"<a href=\"{link}\">#{r['num']}</a> — @{html.escape(r['owner_username'])}\n"
                f"   {html.escape(r['model'] or '-')} · "
                f"{html.escape(r['backdrop'] or '-')} · {html.escape(r['symbol'] or '-')}"
            )
        body = "\n".join(lines)

    nav = []
    if page > 0:
        nav.append(btn("◀️", f"r:{page - 1}"))
    if (page + 1) * RES_PAGE < total:
        nav.append(btn("▶️", f"r:{page + 1}"))
    buttons = [nav] if nav else []
    buttons.append([btn("⬅️ Назад", "back"), btn("🏠 Меню", "menu")])
    await edit(
        cb,
        f"{filters_text(st)}\n\nНайдено: {total}\n\n{body}",
        kb(buttons),
    )


@dp.callback_query(F.data.startswith("r:"))
async def results_page(cb: CallbackQuery):
    await show_results(cb, int(cb.data.split(":")[1]))


# ---------- запуск ----------
def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")
    if not WEBHOOK_URL:
        raise RuntimeError("Render не передал RENDER_EXTERNAL_URL")
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("Не задан DATABASE_URL")

    bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    app = web.Application()
    SimpleRequestHandler(
        dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET or None
    ).register(app, path=WEBHOOK_PATH)

    async def health(request):
        return web.Response(text="ok")

    app.router.add_get("/", health)

    async def startup(app):
        await db.init()
        await bot.set_webhook(
            url=f"{WEBHOOK_URL}{WEBHOOK_PATH}", secret_token=WEBHOOK_SECRET or None
        )
        app["collector"] = asyncio.create_task(collector.run())

    async def shutdown(app):
        app["collector"].cancel()
        await bot.delete_webhook()
        await bot.session.close()

    app.on_startup.append(startup)
    app.on_shutdown.append(shutdown)
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", "10000")))


if __name__ == "__main__":
    main()
