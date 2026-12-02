import asyncio
import datetime
import io
import os
import re
import textwrap
import urllib.parse
import urllib3
import requests
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
GROUP_NAME = "ИС120Д"
TZ_CHEL = datetime.timezone(datetime.timedelta(hours=5))

DAYS_RU = {
    0: "ПОНЕДЕЛЬНИК",
    1: "ВТОРНИК",
    2: "СРЕДА",
    3: "ЧЕТВЕРГ",
    4: "ПЯТНИЦА",
    5: "СУББОТА",
    6: "ВОСКРЕСЕНЬЕ"
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9",
    "Referer": "https://uugk.ru",
}

bot = Bot(token=TOKEN)
dp = Dispatcher()

keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🟢 Сегодня"), KeyboardButton(text="🔵 Завтра")],
        [KeyboardButton(text="📄 Скачать полный PDF")]
    ],
    resize_keyboard=True
)

def download_pdf(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=15, verify=False)
        if r.status_code == 200 and r.content.startswith(b"%PDF"):
            return r.content
    except Exception:
        pass
    try:
        r = requests.get(f"https://corsproxy.io?{urllib.parse.quote(url, safe='')}", timeout=20)
        if r.status_code == 200 and r.content.startswith(b"%PDF"):
            return r.content
    except Exception:
        pass
    r = requests.get(f"https://allorigins.win{urllib.parse.quote(url, safe='')}", timeout=25)
    r.raise_for_status()
    return r.content

def find_kreativ_pdf():
    for page_url in ["https://uugk.ru", "https://uugk.ru"]:
        try:
            r = requests.get(page_url, headers=HEADERS, timeout=15, verify=False)
            if r.status_code == 200:
                text = r.text.replace("\\/", "/")
                pdfs = re.findall(r'https?://[^\s"\'<>()\]]+\.pdf', text, re.IGNORECASE)
                for link in pdfs:
                    decoded = urllib.parse.unquote(link)
                    if "креатив" in decoded.lower() or "kreativ" in decoded.lower():
                        return decoded.split("/")[-1], link
        except Exception:
            pass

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

    today = datetime.datetime.now(TZ_CHEL).date()
    monday = today - datetime.timedelta(days=today.weekday())
    for week_offset in [0, 7, -7]:
        mon = monday + datetime.timedelta(days=week_offset)
        sat = mon + datetime.timedelta(days=5)
        d1, d2 = mon.strftime("%d.%m.%Y"), sat.strftime("%d.%m.%Y")
        base = f"https://uugk.ru{d1}-po-{d2}-ok-kreativ"
        for url in [f"{base}-4.pdf", f"{base}.pdf"] + [f"{base}-{i}.pdf" for i in range(1, 10)]:
            try:
                content = download_pdf(url)
                if content and content.startswith(b"%PDF"):
                    return f"{d1} — {d2}", url
            except Exception:
                continue

    return None, None
def parse_day_for_group(pdf_bytes, target_day_name):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    lessons = []

    for page in doc:
        words = page.get_text("words")
        group_boxes = [w for w in words if GROUP_NAME.lower() in w[4].lower()]
        if not group_boxes:
            continue

        gx0 = group_boxes[0][0]
        other_groups = [
            w for w in words
            if re.match(r'^[А-ЯA-Z]{2,4}\d{2,3}[А-ЯA-Z]?$', w[4])
            and GROUP_NAME.lower() not in w[4].lower()
            and abs(w[1] - group_boxes[0][1]) < 25
            and w[0] > gx0 + 20
        ]
        col_left = gx0 - 35
        col_right = min([w[0] - 10 for w in other_groups]) if other_groups else page.rect.width - 15

        day_y_start = None
        day_y_end = page.rect.height

        all_day_markers = []
        for w in words:
            w_up = w[4].upper()
            for d_name in DAYS_RU.values():
                if d_name[:5] in w_up and w[0] < 130:
                    all_day_markers.append((w[1], d_name))

        all_day_markers.sort(key=lambda x: x[0])
        for idx, (y_pos, d_name) in enumerate(all_day_markers):
            if target_day_name[:5] in d_name:
                day_y_start = y_pos - 12
                if idx + 1 < len(all_day_markers):
                    day_y_end = all_day_markers[idx + 1][0] - 12
                break

        if day_y_start is None:
            continue

        cell_words = [
            w for w in words
            if col_left <= w[0] <= col_right and day_y_start <= w[1] <= day_y_end
        ]
        time_words = [
            w for w in words
            if w[0] < col_left and day_y_start <= w[1] <= day_y_end
        ]

        cell_words.sort(key=lambda w: (round(w[1] / 6), w[0]))
        lines = []
        curr_y = None
        curr_line = []
        for w in cell_words:
            if curr_y is None or abs(w[1] - curr_y) <= 7:
                curr_line.append((w[1], w[4]))
                if curr_y is None:
                    curr_y = w[1]
            else:
                lines.append((curr_y, " ".join([x[1] for x in curr_line])))
                curr_y = w[1]
                curr_line = [(w[1], w[4])]
        if curr_line:
            lines.append((curr_y, " ".join([x[1] for x in curr_line])))

        time_items = []
        for w in time_words:
            if re.match(r'^\d{1,2}[:.]\d{2}', w[4]) or re.match(r'^[1-7]$', w[4]):
                time_items.append((w[1], w[4]))

        if lines:
            lessons.append((lines, time_items))
            break

    return lessons

def get_font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def draw_terminal_card(day_title, date_str, parsed_data):
    width = 920
    bg_color = (18, 21, 28)
    header_bg = (30, 35, 46)
    border_color = (52, 61, 78)
    green = (80, 250, 123)
    cyan = (139, 233, 253)
    yellow = (241, 250, 140)
    white = (248, 248, 242)
    muted = (130, 143, 166)

    font_cmd = get_font(20, bold=True)
    font_text = get_font(21, bold=False)
    font_small = get_font(17, bold=False)

    render_blocks = []
    if not parsed_data:
        render_blocks.append(("warn", f"# На {day_title.lower()} ({date_str}) пары для {GROUP_NAME} не найдены."))
        render_blocks.append(("muted", "# Возможно, выходной день или расписание ещё не обновлено."))
    else:
        lines, time_items = parsed_data[0]
        last_y = None
        for y_pos, text in lines:
            if GROUP_NAME.lower() in text.lower():
                continue
            if last_y is not None and (y_pos - last_y) > 22:
                render_blocks.append(("sep", ""))
            last_y = y_pos

            near_times = [t[1] for t in time_items if abs(t[0] - y_pos) < 18]
            time_prefix = f"[{' '.join(near_times)}] " if near_times else ""

            wrapped = textwrap.wrap(time_prefix + text, width=56)
            for w_line in wrapped:
                render_blocks.append(("lesson", w_line))

    line_height = 32
    content_height = max(220, len(render_blocks) * line_height + 160)
    height = content_height + 60

    img = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, width - 12, height - 12], radius=16, fill=bg_color, outline=border_color, width=2)
    draw.rounded_rectangle([12, 12, width - 12, 62], radius=16, fill=header_bg)
    draw.rectangle([12, 42, width - 12, 62], fill=header_bg)
    draw.line([12, 62, width - 12, 62], fill=border_color, width=2)

    draw.ellipse([34, 29, 50, 45], fill=(255, 95, 86))
    draw.ellipse([60, 29, 76, 45], fill=(255, 189, 46))
    draw.ellipse([86, 29, 102, 45], fill=(39, 201, 63))

    draw.text((125, 25), f"python3 raspa_uugk.py — {GROUP_NAME}", fill=muted, font=font_small)

    y = 82
    draw.text((34, y), "student@uugk", fill=green, font=font_cmd)
    draw.text((168, y), ":", fill=white, font=font_cmd)
    draw.text((182, y), "~/schedule", fill=cyan, font=font_cmd)
    draw.text((315, y), f"$ ./show.py --day {day_title} ({date_str})", fill=white, font=font_cmd)

    y += 42
    draw.line([34, y, width - 34, y], fill=border_color, width=1)
    y += 18

    for kind, txt in render_blocks:
        if kind == "sep":
            draw.line([34, y + 12, width - 34, y + 12], fill=(38, 44, 58), width=1)
            y += 24
        elif kind == "warn":
            draw.text((34, y), txt, fill=yellow, font=font_text)
            y += line_height
        elif kind == "muted":
            draw.text((34, y), txt, fill=muted, font=font_small)
            y += line_height
        else:
            if txt.startswith("[") and "]" in txt:
                bracket_end = txt.index("]") + 1
                t_part = txt[:bracket_end]
                rest_part = txt[bracket_end:]
                draw.text((34, y), t_part, fill=yellow, font=font_text)
                offset_x = 34 + draw.textlength(t_part, font=font_text)
                draw.text((offset_x, y), rest_part, fill=white, font=font_text)
            else:
                draw.text((34, y), "  " + txt, fill=white, font=font_text)
            y += line_height

    draw.text((34, height - 42), f"[OK] ОК «Креатив» | Группа: {GROUP_NAME} | Обновлено с uugk.ru", fill=green, font=font_small)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
async def handle_day_request(message: types.Message, offset_days: int):
    target_dt = datetime.datetime.now(TZ_CHEL) + datetime.timedelta(days=offset_days)
    day_idx = target_dt.weekday()
    day_name = DAYS_RU[day_idx]
    date_str = target_dt.strftime("%d.%m.%Y")

    if day_idx == 6:
        img_bytes = draw_terminal_card(day_name, date_str, [])
        photo = BufferedInputFile(img_bytes, filename="sunday.png")
        await message.answer_photo(photo, caption=f"📅 {day_name.capitalize()} ({date_str}) — выходной день!")
        return

    wait_msg = await message.answer(f"⏳ Загружаю терминал для {GROUP_NAME} на {day_name.lower()} ({date_str})...")
    try:
        title, url = find_kreativ_pdf()
        if not url:
            await wait_msg.edit_text("❌ Не удалось найти файл расписания ОК «Креатив» на сайте ЮУГК.")
            return

        pdf_bytes = download_pdf(url)
        parsed = parse_day_for_group(pdf_bytes, day_name)
        img_bytes = draw_terminal_card(day_name, date_str, parsed)

        photo = BufferedInputFile(img_bytes, filename=f"raspa_{date_str}.png")
        await wait_msg.delete()
        await message.answer_photo(
            photo,
            caption=f"🖥 **{day_name.capitalize()} ({date_str})** — группа {GROUP_NAME}",
            parse_mode="Markdown"
        )
    except Exception as e:
        await wait_msg.edit_text(f"⚠️ Ошибка выполнения скрипта: {e}")

@dp.message(CommandStart())
async def start_handler(message: types.Message):
    await message.answer(
        f"💻 Терминал расписания ЮУГК запущен.\nГруппа: **{GROUP_NAME}** (ОК «Креатив»)\n\nВыберите вкладку:",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )

@dp.message(F.text == "🟢 Сегодня")
async def today_handler(message: types.Message):
    await handle_day_request(message, 0)

@dp.message(F.text == "🔵 Завтра")
async def tomorrow_handler(message: types.Message):
    await handle_day_request(message, 1)

@dp.message(F.text == "📄 Скачать полный PDF")
async def pdf_handler(message: types.Message):
    await message.answer("⏳ Скачиваю исходный PDF ОК «Креатив»...")
    try:
        title, url = find_kreativ_pdf()
        if not url:
            await message.answer("❌ Файл не найден на сайте.")
            return
        pdf_bytes = download_pdf(url)
        doc = BufferedInputFile(pdf_bytes, filename="Raspisanie_Kreativ.pdf")
        await message.answer_document(doc, caption=f"📌 {title}")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
