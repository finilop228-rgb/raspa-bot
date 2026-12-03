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
    for fn in os.listdir("."):
        if fn.lower().endswith(".ttf"):
            try:
                return ImageFont.truetype(fn, size)
            except Exception:
                pass
    return ImageFont.load_default()

def safe_text(text):
    """Оставляет только символы, которые точно есть в шрифте, чтобы убрать квадратики"""
    text = text.replace(":", " ").replace(".", " ").replace("•", "-").replace("—", "-").replace("–", "-")
    return re.sub(r'[^а-яА-ЯёЁa-zA-Z0-9\s\-/()"]', '', text).strip()

def draw_hud_box(draw, coords, fill, outline, cut=24, width=3):
    """Рисует скошенное диалоговое окно HUD в стиле Cyberpunk 2077"""
    x1, y1, x2, y2 = coords
    pts = [
        (x1 + cut, y1),
        (x2, y1),
        (x2, y2 - cut),
        (x2 - cut, y2),
        (x1, y2),
        (x1, y1 + cut)
    ]
    draw.polygon(pts, fill=fill, outline=outline)
    for i in range(len(pts)):
        draw.line([pts[i], pts[(i + 1) % len(pts)]], fill=outline, width=width)

def draw_schedule_card(day_title, date_str, parsed_data):
    width = 960
    # Палитра диалогового окна Cyberpunk 2077
    bg_dark = (10, 9, 16)
    hud_bg = (22, 12, 20)
    dialog_row_bg = (34, 16, 28)
    cp_red = (255, 38, 72)
    cp_cyan = (0, 240, 255)
    cp_yellow = (252, 238, 10)
    cp_white = (245, 245, 250)

    lessons_list = []
    if parsed_data:
        lines, time_items = parsed_data[0]

        # 1. Группируем time_items (номера пар 1..7 и время 08:30, 10:05) в слоты по Y-координате
        time_items_sorted = sorted(time_items, key=lambda x: x[0])
        slots = []
        for ty, tval in time_items_sorted:
            if re.match(r'^[1-7]$', tval.strip()):
                slots.append({"y": ty, "num": tval.strip(), "times": [], "texts": []})
            elif re.match(r'^\d{1,2}[:.]\d{2}', tval.strip()):
                if slots and abs(ty - slots[-1]["y"]) < 55:
                    slots[-1]["times"].append(tval.strip())
                else:
                    slots.append({"y": ty, "num": str(len(slots) + 1), "times": [tval.strip()], "texts": []})

        # 2. Если слоты времени найдены, распределяем строки предметов по ближайшему слоту времени
        if slots:
            for ly, ltext in lines:
                if GROUP_NAME.lower() in ltext.lower():
                    continue
                # Находим ближайший по Y слот (с небольшим смещением вверх, так как номер пары обычно на уровне первой строки предмета)
                best_slot = min(slots, key=lambda s: abs((ly - 10) - s["y"]))
                best_slot["texts"].append(ltext.strip())

            for idx, sl in enumerate(slots):
                if not sl["texts"]:
                    continue
                full_txt = " ".join(sl["texts"])
                # Убираем дублирующиеся номера/время, если они случайно попали внутрь текста ячейки
                full_txt = re.sub(r'^[1-7]\s+\d{1,2}[:.]\d{2}\s*[-–]?\s*\d{0,2}[:.]?\d{0,2}\s*', '', full_txt)
                time_str = " - ".join(sl["times"][:2]) if sl["times"] else ""
                cab_match = re.search(r'(?:каб\.?\s*)?(\d{3}[а-яА-Я]?)\s*$', full_txt)
                cab_str = cab_match.group(1) if cab_match else ""
                subj_str = full_txt[:cab_match.start()].strip() if cab_match else full_txt
                lessons_list.append({
                    "num": f"0{sl['num']}",
                    "subject": safe_text(subj_str),
                    "time": safe_text(time_str),
                    "cab": safe_text(cab_str)
                })
        else:
            # Резервное разбиение, если левый столбец времени не захватился
            blocks = []
            curr = []
            last_y = None
            for ly, ltext in lines:
                if GROUP_NAME.lower() in ltext.lower():
                    continue
                if last_y is not None and (ly - last_y) > 16:
                    if curr:
                        blocks.append(" ".join(curr))
                    curr = []
                last_y = ly
                curr.append(ltext.strip())
            if curr:
                blocks.append(" ".join(curr))

            for idx, btxt in enumerate(blocks):
                cab_match = re.search(r'(?:каб\.?\s*)?(\d{3}[а-яА-Я]?)\s*$', btxt)
                cab_str = cab_match.group(1) if cab_match else ""
                subj_str = btxt[:cab_match.start()].strip() if cab_match else btxt
                lessons_list.append({
                    "num": f"0{idx + 1}",
                    "subject": safe_text(subj_str),
                    "time": "",
                    "cab": safe_text(cab_str)
                })

    # Расчет размеров окна
    row_height = 175
    margin_x = 36
    margin_y = 40
    header_h = 165
    body_h = max(210, len(lessons_list) * row_height + 35) if lessons_list else 210
    height = margin_y * 2 + header_h + body_h + 75

    img = Image.new("RGB", (width, height), bg_dark)
    draw = ImageDraw.Draw(img)

    # Фоновая сетка HUD
    for gx in range(0, width, 40):
        draw.line([(gx, 0), (gx, height)], fill=(18, 16, 28), width=1)
    for gy in range(0, height, 40):
        draw.line([(0, gy), (width, gy)], fill=(18, 16, 28), width=1)

    # Крупные шрифты
    font_title = get_font(42)
    font_sub = get_font(28)
    font_subj = get_font(28)
    font_time = get_font(25)
    font_cab = get_font(30)
    font_tag = get_font(20)

    win_x1, win_y1 = margin_x, margin_y
    win_x2, win_y2 = width - margin_x, height - margin_y

    # Главное диалоговое HUD-окно
    draw_hud_box(draw, [win_x1, win_y1, win_x2, win_y2], fill=hud_bg, outline=cp_red, cut=32, width=3)

    # Верхний ярлык диалога
    draw.rectangle([win_x1 + 32, win_y1, win_x1 + 330, win_y1 + 34], fill=cp_red)
    draw.text((win_x1 + 48, win_y1 + 5), safe_text(f"DIALOG // {GROUP_NAME}"), fill=bg_dark, font=font_tag)

    # Заголовок и дата (без точек, чтобы не было квадратиков)
    draw.text((win_x1 + 35, win_y1 + 50), safe_text(f"ЮУГК - {GROUP_NAME}"), fill=cp_yellow, font=font_title)
    draw.text((win_x1 + 35, win_y1 + 108), safe_text(f"{day_title.upper()}  {date_str.replace('.', ' ')}"), fill=cp_cyan, font=font_sub)

    # Неоновый разделитель
    sep_y = win_y1 + header_h
    draw.line([(win_x1 + 25, sep_y), (win_x2 - 25, sep_y)], fill=cp_red, width=2)
    draw.rectangle([win_x2 - 150, sep_y - 4, win_x2 - 25, sep_y + 4], fill=cp_cyan)

    y_cur = sep_y + 24

    if not lessons_list:
        draw.text((win_x1 + 40, y_cur + 40), "ПАР НЕ ОБНАРУЖЕНО", fill=cp_yellow, font=font_title)
        draw.text((win_x1 + 40, y_cur + 100), "ВЫХОДНОЙ ИЛИ НЕТ ДАННЫХ", fill=cp_cyan, font=font_time)
    else:
        for idx, item in enumerate(lessons_list):
            ry1 = y_cur
            ry2 = y_cur + row_height - 18

            # Плашка реплики диалога (без римских цифр)
            is_first = (idx == 0)
            draw_hud_box(
                draw,
                [win_x1 + 25, ry1, win_x2 - 25, ry2],
                fill=dialog_row_bg,
                outline=cp_cyan if is_first else (150, 35, 58),
                cut=18,
                width=2
            )

            # Желтая полоса выбора слева
            draw.rectangle([win_x1 + 25, ry1 + 18, win_x1 + 34, ry2], fill=cp_yellow if is_first else cp_red)

            # Номер пары (01, 02, 03) и время
            header_line = f"{item['num']}   {item['time']}" if item["time"] else f"ПАРА {item['num']}"
            draw.text((win_x1 + 52, ry1 + 16), header_line, fill=cp_cyan, font=font_time)

            # Название предмета и преподаватель (крупно, в 2 строки)
            wrapped = textwrap.wrap(item["subject"], width=26)[:2]
            for li, line_txt in enumerate(wrapped):
                draw.text((win_x1 + 52, ry1 + 54 + li * 38), line_txt, fill=cp_white, font=font_subj)

            # Блок кабинета справа
            if item["cab"]:
                cx1 = win_x2 - 185
                cy1 = ry1 + 24
                cx2 = win_x2 - 45
                cy2 = ry2 - 24
                draw_hud_box(draw, [cx1, cy1, cx2, cy2], fill=cp_red, outline=cp_yellow, cut=12, width=2)
                draw.text((cx1 + 18, cy1 + 8), "КАБ", fill=cp_yellow, font=font_tag)
                draw.text((cx1 + 18, cy1 + 36), item["cab"], fill=cp_white, font=font_cab)

            y_cur += row_height

    # Подвал окна
    foot_y = win_y2 - 48
    draw.text((win_x1 + 35, foot_y), f"ВСЕГО ПАР: {len(lessons_list)}", fill=cp_yellow, font=font_time)
    draw.text((win_x2 - 210, foot_y), "UUGK RU", fill=cp_red, font=font_time)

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
