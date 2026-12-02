import asyncio
import datetime
import os
import re
import urllib.parse
import requests
import pymupdf as fitz
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
GROUP_NAME = "ИС120Д"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
    "Referer": "https://uugk.ru",
}

bot = Bot(token=TOKEN)
dp = Dispatcher()

keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🖼 Расписание ИС120Д (фото)")],
        [KeyboardButton(text="📄 Скачать PDF ОК Креатив")]
    ],
    resize_keyboard=True
)

def check_pdf_url(url):
    try:
        r = requests.head(url, headers=HEADERS, timeout=5, allow_redirects=True)
        if r.status_code == 200 and "pdf" in r.headers.get("Content-Type", "").lower():
            return True
    except Exception:
        pass
    return False

def find_kreativ_pdf():
    # Способ 1: WordPress REST API (страница raspisanie-zanyatiy)
    try:
        api = requests.get("https://uugk.ru", headers=HEADERS, timeout=12)
        if api.status_code == 200 and api.json():
            content = api.json()[0].get("content", {}).get("rendered", "").replace("\\/", "/")
            pdfs = re.findall(r'https?://[^\s"\'<>]+\.pdf', content, re.IGNORECASE)
            for link in pdfs:
                decoded = urllib.parse.unquote(link)
                if "креатив" in decoded.lower() or "kreativ" in decoded.lower():
                    return decoded.split("/")[-1], link
    except Exception:
        pass

    # Способ 2: Умный подбор прямой ссылки по датам текущей (и следующей) недели
    today = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    
    # Проверяем текущую неделю, следующую неделю и прошлую неделю
    for week_offset in [0, 7, -7]:
        mon = monday + datetime.timedelta(days=week_offset)
        sat = mon + datetime.timedelta(days=5)
        d1 = mon.strftime("%d.%m.%Y")
        d2 = sat.strftime("%d.%m.%Y")
        
        base = f"https://uugk.ru/wp-content/uploads/2026/08/raspisanie-{d1}-po-{d2}-ok-kreativ"
        candidates = [f"{base}.pdf"] + [f"{base}-{i}.pdf" for i in range(1, 15)]
        
        for url in candidates:
            if check_pdf_url(url):
                return f"Расписание {d1} по {d2} ОК Креатив", url

    # Способ 3: Загрузка страницы через прокси-ридер (обход гео-фильтра Нидерландов)
    try:
        proxy_resp = requests.get("https://r.jina.ai/https://uugk.ru", timeout=20)
        if proxy_resp.status_code == 200:
            pdfs = re.findall(r'https?://[^\s"\'<>()\]]+\.pdf', proxy_resp.text, re.IGNORECASE)
            for link in pdfs:
                decoded = urllib.parse.unquote(link)
                if "креатив" in decoded.lower() or "kreativ" in decoded.lower():
                    return decoded.split("/")[-1], link
    except Exception:
        pass

    return None, None

def render_group_images(pdf_bytes):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        text = page.get_text()
        if GROUP_NAME.lower() in text.lower():
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            images.append(pix.tobytes("png"))
    return images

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
        title, url = find_kreativ_pdf()
        if not url:
            await message.answer("Не удалось найти файл для ОК «Креатив». Возможно, расписание на новую неделю ещё не выложили.")
            return
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        doc = BufferedInputFile(resp.content, filename="Raspisanie_Kreativ.pdf")
        await message.answer_document(doc, caption=f"📌 {title}")
    except Exception as e:
        await message.answer(f"Ошибка при загрузке: {e}")

@dp.message(F.text == "🖼 Расписание ИС120Д (фото)")
async def send_schedule_photo(message: types.Message):
    await message.answer("Готовлю картинку с расписанием для ИС120Д...")
    try:
        title, url = find_kreativ_pdf()
        if not url:
            await message.answer("Файл для ОК «Креатив» пока не найден на сайте ЮУГК.")
            return
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        images = render_group_images(resp.content)
        if not images:
            await message.answer(f"Страница с группой {GROUP_NAME} не найдена в файле {title}.")
            return
        for idx, img_bytes in enumerate(images):
            photo = BufferedInputFile(img_bytes, filename=f"raspisanie_{idx+1}.png")
            caption = f"📌 {title} (группа {GROUP_NAME})" if idx == 0 else None
            await message.answer_photo(photo, caption=caption)
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
