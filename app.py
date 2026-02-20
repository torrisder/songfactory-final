import asyncio
import requests
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from openai import OpenAI

# 🔑 ВСТАВЬ СВОИ КЛЮЧИ
import os

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SUNO_API_KEY = os.getenv("SUNO_API_KEY")

WEBHOOK_PATH = "/telegram-webhook"
WEBHOOK_SECRET = "supersecret"
BASE_WEBHOOK_URL = "https://songfactory-final.onrender.com/"

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
client = OpenAI(api_key=OPENAI_API_KEY)

user_data = {}

# =====================
# TELEGRAM START
# =====================
@dp.message(CommandStart())
async def start(message: types.Message):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎵 Романтичная", callback_data="genre_romantic")]
    ])
    await message.answer("Выбери жанр:", reply_markup=keyboard)

# =====================
# SUNO CALLBACK
# =====================
async def suno_callback(request):
    data = await request.json()
    print("Suno callback:", data)

    audio_url = None

    try:
        records = data.get("data", {}).get("response", [])
        if records:
            audio_url = records[0].get("audioUrl")
    except:
        pass

    if audio_url:
        # отправляем всем (пока для теста)
        for user_id in user_data:
            await bot.send_audio(user_id, audio_url)

    return web.Response(text="OK")

# =====================
# WEBHOOK SETUP
# =====================
async def on_startup(app):
    await bot.set_webhook(
        f"{BASE_WEBHOOK_URL}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET
    )

def main():
    app = web.Application()
    app.router.add_post("/suno-callback", suno_callback)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET
    ).register(app, path=WEBHOOK_PATH)

    setup_application(app, dp)

    web.run_app(app, host="0.0.0.0", port=8000)

if __name__ == "__main__":
    main()