import asyncio
import io
import os
import requests
import pypdf
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

TOKEN = os.getenv("9207007877:AAEcVeu3Q5kKWvGXUXCi2fBM4Y7Mkn6fnCg")
URL = "https://uugk.ru"
GROUP_NAME = "ИС120Д"

bot = Bot(token=TOKEN)
dp = Dispatcher()

keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📅 Расписание ИС120Д (текст)")],
        [KeyboardButton(text="📄 Скачать PDF ОК Креатив")]
    ],
    resize_keyboard=True
)

def find_kreativ_pdf():
    resp = requests.get(URL, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.find_all("a", href=True):
        text = a.get_text(" ", strip=True).lower()
        href = a["href"]
        if ".pdf" in href.lower() and "креатив" in text:
            if not href.startswith("http"):
                href = "https://uugk.ru" + href
            return a.get_text(" ", strip=True), href
    return None, None

def extract_group_text(pdf_url):
    resp = requests.get(pdf_url, timeout=20)
    resp.raise_for_status()
    reader = pypdf.PdfReader(io.BytesIO(resp.content))
    result_pages = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        if GROUP_NAME.lower() in txt.lower():
            lines = [line.strip() for line in txt.splitlines() if line.strip()]
            result_pages.append("\n".join(lines))
    return "\n\n---\n\n".join(result_pages)

@dp.message(CommandStart())
async def start_handler(message: types.Message):
    await message.answer(
        f"Привет! Я бот расписания ЮУГК для группы {GROUP_NAME} (ОК «Креатив»).\nНажми на кнопку ниже:",
        reply_markup=keyboard
    )

@dp.message(F.text == "📄 Скачать PDF ОК Креатив")
async def send_pdf(message: types.Message):
    await message.answer("Ищу свежий файл на сайте ЮУГК...")
    try:
        title, link = find_kreativ_pdf()
        if not link:
            await message.answer("Файл для ОК «Креатив» сейчас не найден на сайте.")
            return
        await message.answer(f"📌 **{title}**\nСкачать: {link}", parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"Ошибка при поиске файла: {e}")

@dp.message(F.text == "📅 Расписание ИС120Д (текст)")
async def send_schedule(message: types.Message):
    await message.answer("Загружаю расписание для ИС120Д...")
    try:
        title, link = find_kreativ_pdf()
        if not link:
            await message.answer("Файл для ОК «Креатив» не найден.")
            return
        text = extract_group_text(link)
        if not text:
            await message.answer(f"Группа {GROUP_NAME} не найдена в файле {title}.\nСсылка на PDF: {link}")
            return
        header = f"📌 **{title}**\n\n"
        full_msg = header + text
        for i in range(0, len(full_msg), 4000):
            await message.answer(full_msg[i:i+4000])
    except Exception as e:
        await message.answer(f"Не удалось прочитать расписание: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
