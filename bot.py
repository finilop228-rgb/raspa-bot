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
    try:
        r = requests.get(target_url, headers=HEADERS, timeout=15, verify=False)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    encoded = urllib.parse.quote(target_url, safe="")

    try:
        p1 = "https://allorigins.win" + "/raw?url=" + encoded
        r = requests.get(p1, timeout=20)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    try:
        p2 = "https://corsproxy.io" + "/?" + encoded
        r = requests.get(p2, timeout=20)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    try:
        p3 = "https://codetabs.com" + "/v1/proxy?quest=" + encoded
        r = requests.get(p3, timeout=20)
        if r.status_code == 200:
            if not is_pdf or r.content.startswith(b"%PDF"):
                return r.content
    except Exception:
        pass

    raise RuntimeError("Сайт uugk.ru временно не отдал PDF-файл для зарубежного сервера.")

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
        group_boxes = [w for w in words if group_norm in normalize_str(w[4])]
        if not group_boxes:
            continue

        gx0 = group_boxes[0][0]
        gx1 = group_boxes[0][2]
        gy0 = group_boxes[0][1]

        other_groups = [
            w for w in words
            if re.match(r'^[а-яa-z]{2,4}[-–]?\d{2,3}[а-яa-z]?$', w[4].lower())
            and group_norm not in normalize_str(w[4])
            and abs(w[1] - gy0) < 35
            and w[0] > gx1 + 10
        ]
        col_left = gx0 - 45
        col_right = min([w[0] - 8 for w in other_groups]) if other_groups else page.rect.width - 15

        all_day_markers = []
        for w in words:
            if w[1] <= gy0 + 10:
                continue
            w_norm = normalize_str(w[4])
            for d_name in DAYS_RU.values():
                d_norm = normalize_str(d_name)[:5]
                if d_norm in w_norm:
                    all_day_markers.append((w[1], d_norm))

        all_day_markers.sort(key=lambda x: x[0])
        unique_markers = []
        for y_pos, d_norm in all_day_markers:
            if not unique_markers or abs(y_pos - unique_markers[-1][0]) > 25:
                unique_markers.append((y_pos, d_norm))

        day_y_start = None
        day_y_end = page.rect.height
        for idx, (y_pos, d_norm) in enumerate(unique_markers):
            if target_norm == d_norm:
                day_y_start = y_pos + 12
                if idx + 1 < len(unique_markers):
                    day_y_end = unique_markers[idx + 1][0] - 10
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
    # 1. Берем встроенный шрифт с кириллицей прямо из PyMuPDF (fitz)
    font_file = "embedded_cyrillic.ttf"
    if not os.path.exists(font_file):
        try:
            font_obj = fitz.Font("figbo" if bold else "figo")
            with open(font_file, "wb") as f:
                f.write(font_obj.buffer)
        except Exception:
            pass

    if os.path.exists(font_file):
        try:
            return ImageFont.truetype(font_file, size)
        except Exception:
            pass

    # 2. Резервный поиск по всем папкам системы Linux
    for root_dir in ["/usr/share/fonts", "/usr/local/share/fonts"]:
        if os.path.exists(root_dir):
            for dirpath, _, filenames in os.walk(root_dir):
                for fn in filenames:
                    if fn.lower().endswith(".ttf"):
                        try:
                            return ImageFont.truetype(os.path.join(dirpath, fn), size)
                        except Exception:
                            continue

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
def get_font(size, bold=False):
    # Ищем любой загруженный в репозиторий .ttf файл
    for fn in os.listdir("."):
        if fn.lower().endswith(".ttf"):
            try:
                return ImageFont.truetype(fn, size)
            except Exception:
                pass
    return ImageFont.load_default()

def draw_schedule_card(day_title, date_str, parsed_data):
    width = 900
    roman_nums = ["I", "II", "III", "IV", "V", "VI", "VII"]

    # Собираем пары из распарсенных строк
    lessons_list = []
    if parsed_data:
        lines, time_items = parsed_data[0]
        blocks = []
        curr_block = []
        last_y = None
        for y_pos, text in lines:
            if GROUP_NAME.lower() in text.lower():
                continue
            if last_y is not None and (y_pos - last_y) > 22:
                if curr_block:
                    blocks.append(curr_block)
                curr_block = []
            last_y = y_pos
            near_times = [t[1] for t in time_items if abs(t[0] - y_pos) < 18]
            curr_block.append((near_times, text))
        if curr_block:
            blocks.append(curr_block)

        for idx, blk in enumerate(blocks):
            full_txt = " ".join([x[1] for x in blk])
            times_found = []
            for t_arr, _ in blk:
                for t in t_arr:
                    if ":" in t or "." in t:
                        if t not in times_found:
                            times_found.append(t)
            time_str = " - ".join(times_found[:2]) if times_found else ""
            # Пытаемся выделить номер кабинета в конце строки (например, 201 или 006)
            cab_match = re.search(r'(?:каб\.?\s*)?(\d{3}[а-яА-Я]?)\s*$', full_txt)
            cab_str = cab_match.group(1) if cab_match else ""
            subj_str = full_txt[:cab_match.start()].strip() if cab_match else full_txt
            lessons_list.append({
                "num": roman_nums[idx] if idx < len(roman_nums) else str(idx + 1),
                "subject": subj_str,
                "time": time_str,
                "cab": cab_str
            })

    # Расчет высоты картинки
    row_height = 145
    card_top = 240
    card_height = max(220, len(lessons_list) * row_height + 40) if lessons_list else 220
    height = card_top + card_height + 130

    # Рисуем градиентный фон (темно-синий -> фиолетовый)
    img = Image.new("RGB", (width, height), (28, 22, 54))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / height
        r = int(24 + (54 - 24) * ratio)
        g = int(26 + (28 - 26) * ratio)
        b = int(58 + (82 - 58) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    font_header = get_font(42)
    font_sub = get_font(28)
    font_roman = get_font(34)
    font_subj = get_font(28)
    font_time = get_font(22)
    font_cab = get_font(24)

    # Шапка
    draw.text((50, 45), f"ЮУГК • {GROUP_NAME}", fill=(255, 255, 255), font=font_header)
    draw.text((50, 105), "расписание колледжа", fill=(190, 185, 220), font=font_sub)
    draw.text((50, 165), f"{day_title.lower()}, {date_str}", fill=(220, 215, 245), font=font_sub)

    # Главная карточка со скруглением
    draw.rounded_rectangle(
        [40, card_top, width - 40, card_top + card_height],
        radius=28,
        fill=(36, 30, 68),
        outline=(95, 85, 145),
        width=2
    )

    if not lessons_list:
        draw.text((80, card_top + 70), f"На {day_title.lower()} ({date_str}) пар нет.", fill=(245, 245, 255), font=font_subj)
        draw.text((80, card_top + 115), "Выходной или расписание ещё не выложили.", fill=(170, 165, 200), font=font_time)
    else:
        for i, item in enumerate(lessons_list):
            y_row = card_top + 25 + i * row_height
            # Вертикальная цветная полоска слева
            bar_color = (110, 220, 230) if i % 2 == 0 else (165, 120, 255)
            draw.rounded_rectangle([65, y_row + 10, 71, y_row + row_height - 25], radius=3, fill=bar_color)

            # Римская цифра пары
            draw.text((95, y_row + 35), item["num"], fill=(255, 255, 255), font=font_roman)

            # Название предмета (перенос по строкам)
            wrapped_subj = textwrap.wrap(item["subject"], width=28)[:2]
            for line_i, s_line in enumerate(wrapped_subj):
                draw.text((165, y_row + 12 + line_i * 34), s_line, fill=(255, 255, 255), font=font_subj)

            # Время пары
            if item["time"]:
                draw.text((165, y_row + 88), item["time"], fill=(185, 180, 215), font=font_time)

            # Плашка с кабинетом справа
            if item["cab"]:
                cab_w, cab_h = 115, 46
                cab_x = width - 40 - cab_w - 25
                cab_y = y_row + 35
                draw.rounded_rectangle([cab_x, cab_y, cab_x + cab_w, cab_y + cab_h], radius=22, fill=(225, 95, 95))
                draw.text((cab_x + 28, cab_y + 8), item["cab"], fill=(255, 255, 255), font=font_cab)

            # Разделительная линия между парами
            if i < len(lessons_list) - 1:
                draw.line([65, y_row + row_height - 8, width - 65, y_row + row_height - 8], fill=(65, 58, 105), width=2)

    # Подвал
    footer_y = height - 85
    count_txt = f"{len(lessons_list)} пар(ы)" if lessons_list else "Нет занятий"
    draw.text((50, footer_y), count_txt, fill=(245, 245, 255), font=font_sub)
    draw.text((50, footer_y + 38), "uugk.ru", fill=(170, 165, 200), font=font_time)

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
