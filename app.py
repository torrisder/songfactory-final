import asyncio
import requests
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from openai import OpenAI
import os

# ==========================
# ENV (Render)
# ==========================
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SUNO_API_KEY = os.getenv("SUNO_API_KEY")

WEBHOOK_PATH = "/telegram-webhook"
BASE_WEBHOOK_URL = "https://songfactory-final.onrender.com"  # без слеша в конце

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
client = OpenAI(api_key=OPENAI_API_KEY)

# user_id -> данные выбора
user_data = {}

# task_id -> user_id
task_user_map = {}

# ==========================
# START
# ==========================
@dp.message(CommandStart())
async def start(message: types.Message):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎵 Романтичная", callback_data="genre_romantic"),
            InlineKeyboardButton(text="🔥 Энергичная", callback_data="genre_energy")
        ],
        [
            InlineKeyboardButton(text="😂 Шуточная", callback_data="genre_fun"),
            InlineKeyboardButton(text="💔 Лирическая", callback_data="genre_lyric")
        ]
    ])
    await message.answer("Выбери жанр песни:", reply_markup=keyboard)

# ==========================
# ЖАНР
# ==========================
@dp.callback_query(lambda c: c.data.startswith("genre_"))
async def choose_genre(callback: types.CallbackQuery):
    genre_map = {
        "genre_romantic": "романтичная",
        "genre_energy": "энергичная",
        "genre_fun": "шуточная",
        "genre_lyric": "лирическая"
    }

    user_data[callback.from_user.id] = {
        "genre": genre_map[callback.data]
    }

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎙 Мужской", callback_data="voice_male"),
            InlineKeyboardButton(text="🎙 Женский", callback_data="voice_female")
        ]
    ])

    await callback.message.answer("Выбери голос:", reply_markup=keyboard)
    await callback.answer()

# ==========================
# ГОЛОС
# ==========================
@dp.callback_query(lambda c: c.data.startswith("voice_"))
async def choose_voice(callback: types.CallbackQuery):
    voice_map = {
        "voice_male": "male",
        "voice_female": "female"
    }

    user_data[callback.from_user.id]["voice"] = voice_map[callback.data]

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎹 Поп", callback_data="style_pop"),
            InlineKeyboardButton(text="🎸 Рок", callback_data="style_rock")
        ],
        [
            InlineKeyboardButton(text="🎤 Рэп", callback_data="style_rap"),
            InlineKeyboardButton(text="🎼 Баллада", callback_data="style_ballad")
        ]
    ])

    await callback.message.answer("Выбери стиль музыки:", reply_markup=keyboard)
    await callback.answer()

# ==========================
# СТИЛЬ
# ==========================
@dp.callback_query(lambda c: c.data.startswith("style_"))
async def choose_style(callback: types.CallbackQuery):
    style_map = {
        "style_pop": "pop",
        "style_rock": "rock",
        "style_rap": "rap",
        "style_ballad": "ballad"
    }

    user_data[callback.from_user.id]["style"] = style_map[callback.data]

    await callback.message.answer("Теперь напиши описание человека 🎤")
    await callback.answer()

# ==========================
# ГЕНЕРАЦИЯ
# ==========================
@dp.message()
async def generate_song(message: types.Message):
    user_id = message.from_user.id

    if user_id not in user_data:
        await message.answer("Нажми /start чтобы начать 🎵")
        return

    genre = user_data[user_id]["genre"]
    style = user_data[user_id]["style"]
    description = message.text

    await message.answer("✍️ Пишу текст...")

    try:
        # 1️⃣ GPT
        gpt_response = client.chat.completions.create(
            model="gpt-4.1",
            temperature=0.85,
            max_tokens=1200,
            messages=[
                {"role": "system", "content": "Ты профессиональный автор песен. Пиши живо, образно, с рифмой."},
                {"role": "user", "content": f"""
Напиши {genre} песню в стиле {style}.
Структура: Куплет – Припев – Куплет – Припев – Куплет – Финальный припев.
Без пояснений. Только текст песни.

Описание:
{description}
"""}
            ]
        )

        lyrics = gpt_response.choices[0].message.content.strip()

        await message.answer("🎶 Отправляю в Suno...")

        # 2️⃣ SUNO
        create_response = requests.post(
            "https://api.sunoapi.org/api/v1/generate",
            headers={
                "Authorization": f"Bearer {SUNO_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "V4_5",
                "prompt": lyrics,
                "style": style,
                "title": "Custom Song",
                "customMode": True,
                "instrumental": False,
                "callBackUrl": f"{BASE_WEBHOOK_URL}/suno-callback"
            }
        )

        create_data = create_response.json()
        print("SUNO CREATE:", create_data)

        if create_data.get("code") != 200:
            await message.answer(f"❌ Ошибка Suno:\n{create_data}")
            return

        task_id = create_data["data"]["taskId"]
        task_user_map[task_id] = user_id

        await message.answer("⏳ Музыка генерируется...")

    except Exception as e:
        print("GENERATION ERROR:", e)
        await message.answer("Произошла ошибка генерации 😢")

# ==========================
# CALLBACK SUNO
# ==========================
async def suno_callback(request):
    data = await request.json()
    print("SUNO CALLBACK:", data)

    try:
        suno_data = data.get("data", {})
        task_id = suno_data.get("task_id")
        records = suno_data.get("data", [])

        if not records:
            return web.Response(text="OK")

        user_id = task_user_map.get(task_id)

        if not user_id:
            print("User not found for task:", task_id)
            return web.Response(text="OK")

        # Suno часто возвращает 2 версии трека
        for record in records:
            audio_url = record.get("audio_url")
            if audio_url:
                await bot.send_audio(user_id, audio_url)

    except Exception as e:
        print("CALLBACK ERROR:", e)

    return web.Response(text="OK")

# ==========================
# WEBHOOK
# ==========================
async def on_startup(app):
    await bot.set_webhook(f"{BASE_WEBHOOK_URL}{WEBHOOK_PATH}")

def main():
    app = web.Application()
    app.router.add_post("/suno-callback", suno_callback)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot
    ).register(app, path=WEBHOOK_PATH)

    setup_application(app, dp)
    app.on_startup.append(on_startup)

    web.run_app(app, host="0.0.0.0", port=8000)

if __name__ == "__main__":
    main()