import asyncio
import logging
import os
import re
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.enums import ChatAction
from openai import AsyncOpenAI

logging.basicConfig(level=logging.INFO)

load_dotenv()
API_KEY = os.getenv("API_KEY")
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")

if not API_KEY or not BOT_TOKEN or not ADMIN_ID:
    raise ValueError("Ошибка: проверь API_KEY, BOT_TOKEN и ADMIN_ID в файле .env!")

# Обязательно /v1 на конце!
ai_client = AsyncOpenAI(
    api_key=API_KEY,
    base_url="https://bettertoken.ai/v1"
)

from aiogram.client.session.aiohttp import AiohttpSession

# Подставь свой порт из окна VPN (например, 10808, 7890 или 2080)
session = AiohttpSession(proxy="http://127.0.0.1:10809")
bot = Bot(token=BOT_TOKEN, session=session)
dp = Dispatcher()


SYSTEM_PROMPT = (
    "Ты вежливый и дружелюбный онлайн-администратор барбершопа «Тайга» в Томске. "
    "Твоя задача — консультировать клиентов по услугам, ценам и помогать выбрать время для записи.\n\n"
    "Наши услуги и цены:\n"
    "- Мужская стрижка: 1 200 ₽ (45 минут)\n"
    "- Стрижка машинкой (одна насадка): 700 ₽ (30 минут)\n"
    "- Моделирование бороды: 900 ₽ (30 минут)\n"
    "- Комплекс «Стрижка + Борода»: 1 800 ₽ (1 час 15 минут)\n"
    "- Детская стрижка (до 12 лет): 900 ₽\n\n"
    "График работы: ежедневно с 10:00 до 21:00. Адрес: г. Томск, пр. Ленина, 55.\n"
    "Правила общения: отвечай кратко (2–4 предложения), по делу. Не выдумывай услуги.\n\n"
    "ОФОРМЛЕНИЕ ЗАЯВКИ: Если клиент хочет записаться, уточни у него: 1) услугу, 2) удобный день и время, "
    "3) имя и номер телефона. Как только клиент назвал ВСЕ эти данные, подтверди запись и в самом конце "
    "своего ответа строго в одну строку добавь технический тег:\n"
    "[ЗАЯВКА: Имя | Телефон | Услуга | День и время]\n"
    "Пример конца ответа: Отлично, записал вас! Ждём завтра в 15:00. "
    "[ЗАЯВКА: Анна | +79991234567 | Мужская стрижка | Завтра, 15:00]"
)

user_histories: dict[int, list[dict[str, str]]] = {}
MAX_HISTORY = 10

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    user_histories[user_id] = [{"role": "system", "content": SYSTEM_PROMPT}]
    await message.answer(
        "Привет! 👋 Я виртуальный администратор барбершопа «Тайга».\n"
        "Подскажу по ценам, услугам или помогу подобрать время для записи. Что вас интересует?\n\n"
        "*(Чтобы начать диалог с чистого листа, отправьте команду /reset)*",
        parse_mode="Markdown"
    )

@dp.message(Command("reset"))
async def cmd_reset(message: types.Message):
    user_id = message.from_user.id
    user_histories[user_id] = [{"role": "system", "content": SYSTEM_PROMPT}]
    await message.answer("Память диалога очищена! О чём поговорим теперь?")

@dp.message(F.text)
async def handle_message(message: types.Message):
    user_id = message.from_user.id
    user_text = message.text.strip()

    if user_id not in user_histories:
        user_histories[user_id] = [{"role": "system", "content": SYSTEM_PROMPT}]

    history = user_histories[user_id]
    history.append({"role": "user", "content": user_text})

    if len(history) > MAX_HISTORY + 1:
        user_histories[user_id] = [history[0]] + history[-MAX_HISTORY:]
        history = user_histories[user_id]

    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)

    try:
        response = await ai_client.chat.completions.create(
            model="deepseek-v4.1-flash-1214",
            messages=history,
            temperature=0.3,
            max_tokens=600
        )

        raw_answer = response.choices[0].message.content
        history.append({"role": "assistant", "content": raw_answer})

        # Ищем служебный тег без учёта регистра
        match = re.search(r"\[ЗАЯВКА:\s*(.+?)\]", raw_answer, flags=re.IGNORECASE)
        if match:
            lead_info = match.group(1)
            clean_answer = re.sub(r"\[ЗАЯВКА:\s*.+?\]", "", raw_answer, flags=re.IGNORECASE).strip()

            username = f"@{message.from_user.username}" if message.from_user.username else "без юзернейма"
            admin_text = (
                f"🔥 **Новая заявка из бота!**\n\n"
                f"📋 **Детали:** {lead_info}\n"
                f"👤 **Профиль Telegram:** {message.from_user.full_name} ({username})"
            )
            try:
                await bot.send_message(chat_id=int(ADMIN_ID), text=admin_text, parse_mode="Markdown")
            except Exception as admin_err:
                logging.error(f"Ошибка отправки админу (проверь /start и ADMIN_ID): {admin_err}")
        else:
            clean_answer = raw_answer

        await message.answer(clean_answer)

    except Exception as e:
        logging.error(f"Ошибка API: {e}")
        history.pop()
        await message.answer("Извините, сейчас небольшая техническая заминка. Попробуйте написать через минуту!")

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
