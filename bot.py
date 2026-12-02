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
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
URL = "https://uugk.ru"
GROUP_NAME = "ИС120Д"
TZ_CHEL = datetime.timezone(datetime.timedelta(hours=5))

DAYS_RU = {
    0: "Понедельник",
    1: "Вторник",
    2: "Среда",
    3: "Четверг",
    4: "Пятница",
    5: "Суббота",
    6: "Воскресенье"
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
    "Referer": "https://uugk.ru",
}

bot = Bot(token=TOKEN)
dp = Dispatcher()

keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📅 Сегодня"), KeyboardButton(text="📆 Завтра")],
        [KeyboardButton(text="📄 Скачать PDF на неделю")]
    ],
    resize_keyboard=True
)

def fetch_via_proxies(target_url, is_pdf=False):
    # 1. Прямой запрос
    try:
        r = requests.get(target_url, headers=HEADERS, timeout=15, verify=False)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    encoded = urllib.parse.quote(target_url, safe="")

    # 2. Через allorigins.win
    try:
        p1 = "https://allorigins.win" + "/raw?url=" + encoded
        r = requests.get(p1, timeout=20)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    # 3. Через corsproxy.io
    try:
        p2 = "https://corsproxy.io" + "/?" + encoded
        r = requests.get(p2, timeout=20)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    # 4. Через codetabs.com
    p3 = "https://codetabs.com" + "/v1/proxy?quest=" + encoded
    r = requests.get(p3, timeout=25)
    r.raise_for_status()
    return r.content

def download_pdf(url):
    return fetch_via_proxies(url, is_pdf=True)

def find_kreativ_pdf():
    try:
        html_bytes = fetch_via_proxies(URL, is_pdf=False)
        html_text = html_bytes.decode("utf-8", errors="ignore")
        soup = BeautifulSoup(html_text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if ".pdf" in href.lower():
                if href.startswith("/"):
                    href = "https://uugk.ru" + href
                elif not href.startswith("http"):
                    href = "https://uugk.ru" + href
                link_text = a.get_text(" ", strip=True)
                decoded_href = urllib.parse.unquote(href)
                parent_text = a.parent.get_text(" ", strip=True) if a.parent else ""
                search_area = f"{link_text} {decoded_href} {parent_text}".lower()
                if "креатив" in search_area or "kreativ" in search_area:
                    title = link_text if link_text else decoded_href.split("/")[-1]
                    return title, href
    except Exception:
        pass

    fallback_url = "https://uugk.ru" + "/wp-content/uploads/2026/08/raspisanie-30.11.2026-po-05.12.2026-ok-kreativ-4.pdf"
    return "Расписание ОК «Креатив»", fallback_url
def normalize_str(s):
    return re.sub(r'[^а-яa-z0-9]', '', s.lower())

def parse_day_for_group(pdf_bytes, target_day_name):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    lessons = []
    target_norm = normalize_str(target_day_name)[:5]
    group_norm = normalize_str(GROUP_NAME)

    for page in doc:
        words = page.get_text("words")
        # Ищем группу (учитываем и ИС120Д, и ИС-120Д)
        group_boxes = [w for w in words if group_norm in normalize_str(w[4])]
        if not group_boxes:
            continue

        gx0 = group_boxes[0][0]
        gx1 = group_boxes[0][2]
        gy0 = group_boxes[0][1]

        # Ищем соседнюю группу справа в той же шапке таблицы
        other_groups = [
            w for w in words
            if re.match(r'^[а-яa-z]{2,4}[-–]?\d{2,3}[а-яa-z]?$', w[4].lower())
            and group_norm not in normalize_str(w[4])
            and abs(w[1] - gy0) < 35
            and w[0] > gx1 + 10
        ]
        col_left = gx0 - 45
        col_right = min([w[0] - 8 for w in other_groups]) if other_groups else page.rect.width - 15

        # Собираем левую колонку (где написаны дни недели) и склеиваем слова по строкам,
        # на случай если день недели написан с пробелами ("П я т н и ц а")
        left_words = [w for w in words if w[0] < 140 and w[1] > gy0 + 15]
        left_words.sort(key=lambda w: (round(w[1] / 8), w[0]))

        all_day_markers = []
        for d_name in DAYS_RU.values():
            d_norm = normalize_str(d_name)[:5]
            for w in left_words:
                if d_norm in normalize_str(w[4]):
                    all_day_markers.append((w[1], d_norm))

        # Убираем дубликаты маркеров дней, которые стоят рядом по Y
        all_day_markers.sort(key=lambda x: x[0])
        unique_markers = []
        for y_pos, d_norm in all_day_markers:
            if not unique_markers or abs(y_pos - unique_markers[-1][0]) > 25:
                unique_markers.append((y_pos, d_norm))

        day_y_start = None
        day_y_end = page.rect.height
        for idx, (y_pos, d_norm) in enumerate(unique_markers):
            if target_norm == d_norm:
                day_y_start = y_pos - 15
                if idx + 1 < len(unique_markers):
                    day_y_end = unique_markers[idx + 1][0] - 15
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

def ensure_cyrillic_font():
    font_file = "DejaVuSans.ttf"
    if not os.path.exists(font_file):
        font_url = "https://github.com"
        try:
            r = requests.get(font_url, timeout=15)
            if r.status_code == 200 and len(r.content) > 50000:
                with open(font_file, "wb") as f:
                    f.write(r.content)
        except Exception:
            pass
    return font_file

def get_font(size, bold=False):
    local_font = ensure_cyrillic_font()
    if os.path.exists(local_font):
        return ImageFont.truetype(local_font, size)
    for p in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def draw_schedule_card(day_title, date_str, parsed_data):
    width = 900
    bg_color = (22, 25, 34)
    header_bg = (34, 39, 52)
    border_color = (58, 66, 84)
    accent = (100, 210, 255)
    time_color = (250, 215, 110)
    white = (245, 247, 250)
    muted = (150, 160, 180)

    font_title = get_font(26, bold=True)
    font_sub = get_font(20, bold=False)
    font_text = get_font(22, bold=False)
    font_small = get_font(17, bold=False)

    render_blocks = []
    if not parsed_data:
        render_blocks.append(("warn", f"На {day_title.lower()} ({date_str}) занятий для группы {GROUP_NAME} нет."))
        render_blocks.append(("muted", "Возможно, выходной день или расписание на сайте ещё не выложили."))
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
            time_prefix = f"{' • '.join(near_times)}  |  " if near_times else ""

            wrapped = textwrap.wrap(time_prefix + text, width=54)
            for w_line in wrapped:
                render_blocks.append(("lesson", w_line))

    line_height = 34
    content_height = max(200, len(render_blocks) * line_height + 150)
    height = content_height + 50

    img = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, width - 12, height - 12], radius=18, fill=bg_color, outline=border_color, width=2)
    draw.rounded_rectangle([12, 12, width - 12, 92], radius=18, fill=header_bg)
    draw.rectangle([12, 65, width - 12, 92], fill=header_bg)
    draw.line([12, 92, width - 12, 92], fill=border_color, width=2)

    draw.text((34, 24), f"Расписание — группа {GROUP_NAME}", fill=white, font=font_title)
    draw.text((34, 58), f"{day_title}, {date_str}  •  ОК «Креатив»", fill=accent, font=font_sub)

    y = 115
    for kind, txt in render_blocks:
        if kind == "sep":
            draw.line([34, y + 12, width - 34, y + 12], fill=(44, 50, 66), width=1)
            y += 24
        elif kind == "warn":
            draw.text((34, y), txt, fill=time_color, font=font_text)
            y += line_height
        elif kind == "muted":
            draw.text((34, y), txt, fill=muted, font=font_small)
            y += line_height
        else:
            if "  |  " in txt:
                t_part, rest_part = txt.split("  |  ", 1)
                t_part += "  |  "
                draw.text((34, y), t_part, fill=time_color, font=font_text)
                offset_x = 34 + draw.textlength(t_part, font=font_text)
                draw.text((offset_x, y), rest_part, fill=white, font=font_text)
            else:
                draw.text((34, y), txt, fill=white, font=font_text)
            y += line_height

    draw.text((34, height - 40), "ЮУГК • Данные с сайта uugk.ru", fill=muted, font=font_small)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
async def handle_day_request(message: types.Message, offset_days: int):
    target_dt = datetime.datetime.now(TZ_CHEL) + datetime.timedelta(days=offset_days)
    day_idx = target_dt.weekday()
    day_name = DAYS_RU[day_idx]
    date_str = target_dt.strftime("%d.%m.%Y")

    if day_idx == 6:
        img_bytes = draw_schedule_card(day_name, date_str, [])
        photo = BufferedInputFile(img_bytes, filename="vyhodnoy.png")
        await message.answer_photo(photo, caption=f"📅 {day_name}, {date_str} — выходной день.")
        return

    wait_msg = await message.answer(f"⏳ Загружаю расписание для {GROUP_NAME} на {day_name.lower()} ({date_str})...")
    try:
        title, url = find_kreativ_pdf()
        if not url:
            await wait_msg.edit_text("❌ Не удалось найти расписание на сайте ЮУГК.")
            return

        pdf_bytes = download_pdf(url)
        parsed = parse_day_for_group(pdf_bytes, day_name)
        img_bytes = draw_schedule_card(day_name, date_str, parsed)

        photo = BufferedInputFile(img_bytes, filename=f"raspisanie_{date_str}.png")
        await wait_msg.delete()
        await message.answer_photo(
            photo,
            caption=f"📌 Расписание для группы {GROUP_NAME} на {day_name.lower()} ({date_str})"
        )
    except Exception as e:
        await wait_msg.edit_text(f"⚠️ Не получилось загрузить расписание: {e}")

@dp.message(CommandStart())
async def start_handler(message: types.Message):
    await message.answer(
        f"Привет! Я бот с расписанием ЮУГК для группы {GROUP_NAME} (ОК «Креатив»).\n\nНажми на нужную кнопку ниже:",
        reply_markup=keyboard
    )

@dp.message(F.text == "📅 Сегодня")
async def today_handler(message: types.Message):
    await handle_day_request(message, 0)

@dp.message(F.text == "📆 Завтра")
async def tomorrow_handler(message: types.Message):
    await handle_day_request(message, 1)

@dp.message(F.text == "📄 Скачать PDF на неделю")
async def pdf_handler(message: types.Message):
    await message.answer("⏳ Скачиваю файл с расписанием...")
    try:
        title, url = find_kreativ_pdf()
        if not url:
            await message.answer("❌ Файл расписания не найден на сайте.")
            return
        pdf_bytes = download_pdf(url)
        doc = BufferedInputFile(pdf_bytes, filename="Raspisanie_IS120D.pdf")
        await message.answer_document(doc, caption=f"📄 {title}")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка при скачивании файла: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
