
import os
import asyncio
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton
)

TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Каталог для первого запуска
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
    index = int(callback.data.split("_")[1])
    gift = GIFTS[index]

    user_search[callback.from_user.id] = {
        "gift": gift
    }

    await callback.message.edit_text(
        f"🎁 Выбран подарок: {gift}\n\n"
        "Теперь выбери модель, фон и узор. "
        "Эти фильтры добавим следующим этапом.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(
                    text="🔎 Продолжить",
                    callback_data="search"
                )
            ], [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data="gifts"
                )
            ]]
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


async def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в Render")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
