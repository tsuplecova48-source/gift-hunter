
import os
from aiohttp import web
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

WEBHOOK_PATH = "/telegram/webhook"

dp = Dispatcher()

GIFTS = [
    "Зайчик",
    "Роза",
    "Мишка",
    "Сердце",
    "Кристалл",
    "Кольцо",
    "Кубок",
    "Звезда"
]

user_search = {}


def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🎁 Выбрать подарок",
            callback_data="gifts"
        )],
        [InlineKeyboardButton(
            text="🔎 Начать поиск",
            callback_data="search"
        )],
        [InlineKeyboardButton(
            text="ℹ️ О боте",
            callback_data="about"
        )]
    ])


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🎁 Добро пожаловать в Gift Hunter!\n\n"
        "Здесь ты сможешь искать владельцев "
        "коллекционных Telegram-подарков.\n\n"
        "Выбери действие:",
        reply_markup=main_menu()
    )


@dp.callback_query(F.data == "gifts")
async def show_gifts(callback: CallbackQuery):
    buttons = []

    for i, gift in enumerate(GIFTS):
        buttons.append([
            InlineKeyboardButton(
                text=f"🎁 {gift}",
                callback_data=f"gift_{i}"
            )
        ])

    await callback.message.edit_text(
        "Выбери интересующий подарок:",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=buttons
        )
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("gift_"))
async def choose_gift(callback: CallbackQuery):
    try:
        index = int(callback.data.split("_")[1])
        gift = GIFTS[index]
    except (ValueError, IndexError):
        await callback.answer(
            "Подарок не найден",
            show_alert=True
        )
        return

    user_search[callback.from_user.id] = {
        "gift": gift
    }

    await callback.message.edit_text(
        f"🎁 Выбран подарок: {gift}\n\n"
        "Теперь выбери модель, фон и узор. "
        "Эти фильтры добавим следующим этапом.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(
                    text="🔎 Продолжить",
                    callback_data="search"
                )],
                [InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data="gifts"
                )]
            ]
        )
    )
    await callback.answer()


@dp.callback_query(F.data == "search")
async def search(callback: CallbackQuery):
    await callback.message.edit_text(
        "🔎 Поиск владельцев\n\n"
        "Подарок можно выбрать в каталоге.\n\n"
        "Важно: Telegram не предоставляет "
        "глобальный открытый поиск всех владельцев "
        "подарков. Мы сможем искать только по "
        "доступным публичным данным и собранному "
        "индексу профилей.\n\n"
        "Сейчас подключаем каталог и систему поиска.",
        reply_markup=main_menu()
    )
    await callback.answer()


@dp.callback_query(F.data == "about")
async def about(callback: CallbackQuery):
    await callback.message.edit_text(
        "🎁 Gift Hunter\n\n"
        "Поиск коллекционных Telegram-подарков "
        "по модели, фону и узору.\n\n"
        "Результаты будут содержать только "
        "доступные публичные сведения.",
        reply_markup=main_menu()
    )
    await callback.answer()


async def on_startup(bot: Bot):
    await bot.set_webhook(
        url=f"{WEBHOOK_URL}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET or None
    )


async def on_shutdown(bot: Bot):
    await bot.delete_webhook()
    await bot.session.close()


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not WEBHOOK_URL:
        raise RuntimeError(
            "Render не передал RENDER_EXTERNAL_URL"
        )

    bot = Bot(token=TOKEN)

    app = web.Application()

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET or None
    ).register(app, path=WEBHOOK_PATH)

    async def startup(app):
        await on_startup(bot)

    async def shutdown(app):
        await on_shutdown(bot)

    app.on_startup.append(startup)
    app.on_shutdown.append(shutdown)

    port = int(os.getenv("PORT", "10000"))

    web.run_app(
        app,
        host="0.0.0.0",
        port=port
    )


if __name__ == "__main__":
    main()
