import asyncio
import os
import urllib.parse
import requests
import pymupdf as fitz
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
URL = "https://uugk.ru"
GROUP_NAME = "ИС120Д"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://uugk.ru/",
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
    resp = requests.get(URL, headers=HEADERS, timeout=20)
    if resp.status_code != 200:
        raise RuntimeError(f"Сайт ЮУГК вернул код {resp.status_code} (возможно, блокирует IP сервера)")
        
    soup = BeautifulSoup(resp.text, "html.parser")
    all_pdfs = []
    
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if ".pdf" in href.lower():
            if href.startswith("/"):
                href = "https://uugk.ru" + href
            elif not href.startswith("http"):
                href = "https://uugk.ru/" + href
                
            link_text = a.get_text(" ", strip=True)
            decoded_href = urllib.parse.unquote(href)
            parent_text = a.parent.get_text(" ", strip=True) if a.parent else ""
            search_area = f"{link_text} {decoded_href} {parent_text}".lower()
            
            title = link_text if link_text else decoded_href.split("/")[-1]
            all_pdfs.append((title, href))
            
            if "креатив" in search_area or "kreativ" in search_area:
                return title, href
                
    return None, all_pdfs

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
        title, result = find_kreativ_pdf()
        if title:
            resp = requests.get(result, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            doc = BufferedInputFile(resp.content, filename="Raspisanie_Kreativ.pdf")
            await message.answer_document(doc, caption=f"📌 {title}")
        else:
            if not result:
                await message.answer("На странице расписания не найдено ссылок на PDF (возможно, сайт отдал заглушку для зарубежного IP).")
            else:
                links_list = "\n".join([f"• {t}: {u}" for t, u in result[:10]])
                await message.answer(f"Файл «Креатив» не определился, но вот все PDF со страницы:\n\n{links_list}")
    except Exception as e:
        await message.answer(f"Ошибка при загрузке: {e}")

@dp.message(F.text == "🖼 Расписание ИС120Д (фото)")
async def send_schedule_photo(message: types.Message):
    await message.answer("Готовлю картинку с расписанием для ИС120Д...")
    try:
        title, result = find_kreativ_pdf()
        if not title:
            await message.answer("Файл для ОК «Креатив» не найден. Нажми «📄 Скачать PDF ОК Креатив» для проверки доступа к сайту.")
            return
            
        resp = requests.get(result, headers=HEADERS, timeout=20)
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
