import asyncio
import os
import re
import urllib.parse
import requests
import pymupdf as fitz
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
PAGE_URL = "https://uugk.ru"
GROUP_NAME = "ИС120Д"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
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
    # 1. Проверяем WordPress API медиафайлов (без фильтра поиска, берем 30 последних)
    try:
        r = requests.get("https://uugk.ru", headers=HEADERS, timeout=15)
        if r.status_code == 200:
            for item in r.json():
                src = item.get("source_url", "")
                title = item.get("title", {}).get("rendered", "")
                if ".pdf" in src.lower() and ("kreativ" in src.lower() or "креатив" in title.lower()):
                    return title or src.split("/")[-1], src, ""
    except Exception:
        pass

    # 2. Проверяем саму страницу: ищем PDF, iframe, облака (Яндекс, Google, VK)
    resp = requests.get(PAGE_URL, headers=HEADERS, timeout=20)
    html = resp.text.replace("\\/", "/")
    soup = BeautifulSoup(html, "html.parser")

    # Ищем прямые PDF
    pdfs = re.findall(r'https?://[^\s"\'<>]+\.pdf', html, re.IGNORECASE)
    for link in pdfs:
        decoded = urllib.parse.unquote(link)
        if "креатив" in decoded.lower() or "kreativ" in decoded.lower():
            return decoded.split("/")[-1], link, ""

    # Собираем все внешние ссылки и iframe внутри контента страницы, чтобы понять, где лежит расписание
    interesting = []
    for tag in soup.find_all(["a", "iframe"], href=True) + soup.find_all("iframe", src=True):
        url = tag.get("href") or tag.get("src") or ""
        text = tag.get_text(" ", strip=True)
        if any(k in url.lower() or k in text.lower() for k in ["pdf", "креатив", "распис", "disk.yandex", "drive.google", "docs.google", "vk.com", "cloud.mail", "uploads"]):
            interesting.append(f"{text[:40]} -> {url}")

    debug = "\n".join(dict.fromkeys(interesting))[:3500]
    return None, None, debug or "На странице не найдено ни PDF, ни iframe, ни облачных ссылок."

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
    await message.answer("Проверяю источник расписания на сайте ЮУГК...")
    try:
        title, url, debug = find_kreativ_pdf()
        if url:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            doc = BufferedInputFile(resp.content, filename="Raspisanie_Kreativ.pdf")
            await message.answer_document(doc, caption=f"📌 {title}")
        else:
            await message.answer(f"Прямой PDF не сработал. Вот что нашлось на странице расписания:\n\n{debug}")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(F.text == "🖼 Расписание ИС120Д (фото)")
async def send_schedule_photo(message: types.Message):
    await message.answer("Готовлю картинку с расписанием для ИС120Д...")
    try:
        title, url, _ = find_kreativ_pdf()
        if not url:
            await message.answer("Файл для ОК «Креатив» пока не определился. Нажми «📄 Скачать PDF ОК Креатив», чтобы увидеть ссылки со страницы.")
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
