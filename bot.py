import asyncio
import os
import re
import urllib.parse
import requests
import pymupdf as fitz
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
PAGE_URL = "https://uugk.ru"
WP_API_URL = "https://uugk.ru"
GROUP_NAME = "ИС120Д"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json,text/html,*/*;q=0.8",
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

def find_kreativ_pdf():
    # Способ 1: пробуем забрать напрямую через WordPress API (отдаёт самые свежие файлы первыми)
    try:
        api_resp = requests.get(WP_API_URL, headers=HEADERS, timeout=15)
        if api_resp.status_code == 200:
            items = api_resp.json()
            for item in items:
                source_url = item.get("source_url", "")
                title = item.get("title", {}).get("rendered", "") or source_url.split("/")[-1]
                if source_url.lower().endswith(".pdf") and ("kreativ" in source_url.lower() or "креатив" in title.lower()):
                    return title, source_url, ""
    except Exception:
        pass

    # Способ 2: парсим саму страницу расписания
    resp = requests.get(PAGE_URL, headers=HEADERS, timeout=20)
    html = resp.text.replace("\\/", "/")
    raw_links = re.findall(r'(?:https?://[^\s"\'<>]+|/[a-zA-Z0-9_./%-]+)\.pdf', html, re.IGNORECASE)
    
    seen = set()
    all_pdfs = []
    for link in raw_links:
        if link.startswith("/"):
            link = "https://uugk.ru" + link
        if link in seen:
            continue
        seen.add(link)
        decoded = urllib.parse.unquote(link)
        filename = decoded.split("/")[-1]
        all_pdfs.append((filename, link))
        if "креатив" in decoded.lower() or "kreativ" in decoded.lower():
            return filename, link, ""
            
    return None, all_pdfs, f"HTTP {resp.status_code}: {html[:250]}"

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
        title, data, debug_info = find_kreativ_pdf()
        if title:
            resp = requests.get(data, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            doc = BufferedInputFile(resp.content, filename="Raspisanie_Kreativ.pdf")
            await message.answer_document(doc, caption=f"📌 {title}")
        else:
            if not data:
                await message.answer(f"PDF не найдены. Ответ сервера:\n`{debug_info}`")
            else:
                links_list = "\n".join([f"• {t}: {u}" for t, u in data[:10]])
                await message.answer(f"Найдены файлы:\n\n{links_list}")
    except Exception as e:
        await message.answer(f"Ошибка при загрузке: {e}")

@dp.message(F.text == "🖼 Расписание ИС120Д (фото)")
async def send_schedule_photo(message: types.Message):
    await message.answer("Готовлю картинку с расписанием для ИС120Д...")
    try:
        title, data, _ = find_kreativ_pdf()
        if not title:
            await message.answer("Файл для ОК «Креатив» не найден. Нажми «📄 Скачать PDF ОК Креатив» для проверки.")
            return
            
        resp = requests.get(data, headers=HEADERS, timeout=20)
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
        await message.answer(f"Не удалось сделать картинку: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
