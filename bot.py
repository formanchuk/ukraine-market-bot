from telegram import WebAppInfo, Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters, ContextTypes
from flask import Flask, request, jsonify
from flask_cors import CORS
import logging
import sqlite3
import re
from datetime import datetime
from warnings import filterwarnings
from telegram.warnings import PTBUserWarning
import threading
import os

filterwarnings(action="ignore", message=r".*CallbackQueryHandler", category=PTBUserWarning)

TOKEN = os.environ.get('TOKEN', '8935619238:AAG4rSiSWEsNM0NlX0fDivsZ6mWlhEN5ukg')
DB_NAME = "ukraine_market.db"

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# ========== СТАНИ FSM ==========
TITLE, CATEGORY_STEP, DESC_STEP, PRICE_STEP, CITY_STEP, PHOTOS_STEP, CONFIRM_STEP = range(7)
PHONE_STEP = 7
EDIT_PRICE, EDIT_CITY, EDIT_DESC = range(8, 11)
JOB_TITLE, JOB_SALARY, JOB_CITY, JOB_SCHEDULE, JOB_DESC, JOB_CONFIRM = range(11, 17)
RESUME_SPEC, RESUME_EXPERIENCE, RESUME_SKILLS, RESUME_CITY, RESUME_SALARY, RESUME_CONFIRM = range(17, 23)
REPORT_STEP = 30

# ========== БАЗА ДАНИХ ==========
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, 
                  rating REAL DEFAULT 0, sold_count INTEGER DEFAULT 0,
                  bought_count INTEGER DEFAULT 0, status TEXT DEFAULT 'new',
                  city TEXT, phone TEXT, registered_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS goods
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                  title TEXT, category TEXT, price TEXT, description TEXT,
                  city TEXT, photos TEXT, phone TEXT, status TEXT DEFAULT 'active',
                  views INTEGER DEFAULT 0, created_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS jobs
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                  title TEXT, salary TEXT, city TEXT, schedule TEXT,
                  description TEXT, category TEXT, status TEXT DEFAULT 'open',
                  created_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS resumes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                  specialty TEXT, experience TEXT, skills TEXT, city TEXT,
                  salary TEXT, status TEXT DEFAULT 'active',
                  created_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS deals
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  buyer_id INTEGER, seller_id INTEGER, listing_id INTEGER,
                  listing_type TEXT, price TEXT, status TEXT DEFAULT 'pending',
                  created_at TIMESTAMP, completed_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS reports
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER, listing_id INTEGER, reason TEXT,
                  created_at TIMESTAMP)''')
    
    conn.commit()
    conn.close()

def fix_database():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE deals ADD COLUMN completed_at TIMESTAMP")
    except:
        pass
    conn.commit()
    conn.close()

def save_user(user_id, username, first_name, phone=None):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id FROM users WHERE id = ?", (user_id,))
    if not c.fetchone():
        c.execute("INSERT INTO users (id, username, first_name, phone, registered_at) VALUES (?, ?, ?, ?, ?)",
                  (user_id, username, first_name, phone, datetime.now()))
    elif phone:
        phone_clean = re.sub(r'\D', '', phone)
        if len(phone_clean) == 9:
            phone_clean = '+38' + phone_clean
        elif len(phone_clean) == 10:
            phone_clean = '+3' + phone_clean
        elif len(phone_clean) == 11:
            phone_clean = '+' + phone_clean
        c.execute("UPDATE users SET phone = ? WHERE id = ?", (phone_clean, user_id))
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    user = c.fetchone()
    conn.close()
    return dict(user) if user else None

def save_goods(user_id, title, category, price, description, city, photos, phone):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    photos_str = ",".join(photos) if photos else ""
    c.execute('''INSERT INTO goods (user_id, title, category, price, description, city, photos, phone, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
              (user_id, title, category, price, description, city, photos_str, phone, datetime.now()))
    conn.commit()
    conn.close()

def get_goods(category=None):
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    if category and category != "Всі":
        c.execute("SELECT * FROM goods WHERE status='active' AND category=? ORDER BY created_at DESC", (category,))
    else:
        c.execute("SELECT * FROM goods WHERE status='active' ORDER BY created_at DESC")
    goods = [dict(row) for row in c.fetchall()]
    conn.close()
    return goods

def get_goods_by_id(goods_id):
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM goods WHERE id = ?", (goods_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None

def search_goods(query):
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM goods WHERE status='active' AND (title LIKE ? OR description LIKE ?) LIMIT 20", 
              (f"%{query}%", f"%{query}%"))
    results = [dict(row) for row in c.fetchall()]
    conn.close()
    return results

def get_user_stats(user_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT rating, sold_count, bought_count, status, city, phone FROM users WHERE id = ?", (user_id,))
    user = c.fetchone()
    c.execute("SELECT COUNT(*) FROM goods WHERE user_id = ? AND status='active'", (user_id,))
    active_listings = c.fetchone()[0]
    conn.close()
    return {
        'rating': user[0] if user else 0,
        'sold': user[1] if user else 0,
        'bought': user[2] if user else 0,
        'status': user[3] if user else 'new',
        'city': user[4] if user else 'не вказано',
        'phone': user[5] if user else 'не вказано',
        'active_listings': active_listings
    }

# ========== КЛАВІАТУРИ ==========
def main_menu():
    keyboard = [
        [KeyboardButton("🛍️ Товари"), KeyboardButton("💼 Робота")],
        [KeyboardButton("🔍 Пошук"), KeyboardButton("💬 Чати")],
        [KeyboardButton("👤 Профіль"), KeyboardButton("🛡️ Безпека")],
        [KeyboardButton("ℹ️ Про сервіс"), KeyboardButton("🚀 Mini App", web_app=WebAppInfo(url="https://formanchuk.github.io/ukraine-market-app/"))],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def goods_menu():
    keyboard = [
        [InlineKeyboardButton("📱 Електроніка", callback_data="goods_Електроніка"),
         InlineKeyboardButton("🚗 Авто", callback_data="goods_Авто")],
        [InlineKeyboardButton("📚 Книги", callback_data="goods_Книги"),
         InlineKeyboardButton("🏠 Нерухомість", callback_data="goods_Нерухомість")],
        [InlineKeyboardButton("➕ Додати товар", callback_data="add_goods")],
        [InlineKeyboardButton("◀️ Назад", callback_data="back_to_menu")]
    ]
    return InlineKeyboardMarkup(keyboard)

def cancel_button():
    return ReplyKeyboardMarkup([["❌ Скасувати"]], resize_keyboard=True)

def profile_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ Змінити місто", callback_data="profile_edit")],
        [InlineKeyboardButton("📦 Мої оголошення", callback_data="profile_my_goods")],
        [InlineKeyboardButton("📊 Статистика", callback_data="profile_stats")],
        [InlineKeyboardButton("◀️ Назад", callback_data="back_to_menu")]
    ])

def listing_buttons(listing_id, seller_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 Написати продавцю", callback_data=f"contact_{listing_id}_{seller_id}")],
        [InlineKeyboardButton("◀️ Назад", callback_data="back_to_goods")]
    ])

# ========== API СЕРВЕР ==========
flask_app = Flask(__name__)
CORS(flask_app)

@flask_app.route('/api/goods', methods=['GET'])
def get_goods_api():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT id, title, category, price, description, city, photos, phone, created_at FROM goods WHERE status='active' ORDER BY created_at DESC")
    goods = [dict(row) for row in c.fetchall()]
    conn.close()
    return jsonify(goods)

@flask_app.route('/api/goods', methods=['POST'])
def add_good_api():
    data = request.json
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO goods (user_id, title, category, price, description, city, phone, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
              (data.get('user_id'), data.get('title'), data.get('category'), 
               data.get('price'), data.get('description'), data.get('city'), 
               data.get('phone'), datetime.now()))
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

def run_api():
    flask_app.run(port=5000, host='0.0.0.0', debug=False)

# ========== SMART EDIT ==========
async def smart_edit(query, text, reply_markup=None):
    try:
        if query.message.photo:
            await query.edit_message_caption(caption=text, reply_markup=reply_markup)
        else:
            await query.edit_message_text(text=text, reply_markup=reply_markup)
    except:
        if reply_markup:
            await query.message.reply_text(text, reply_markup=reply_markup)
        else:
            await query.message.reply_text(text)

# ========== КОМАНДА START ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user.id, user.username, user.first_name)
    await update.message.reply_text(
        f"🇺🇦 Вітаю, {user.first_name}!\n\nUkraine Market — маркетплейс в Telegram\n\nОберіть дію 👇",
        reply_markup=main_menu()
    )

# ========== ОСНОВНИЙ ОБРОБНИК ==========
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    
    if text == "🛍️ Товари":
        await update.message.reply_text("📦 Категорії:", reply_markup=goods_menu())
    elif text == "💼 Робота":
        await update.message.reply_text("💼 Розділ в розробці", reply_markup=main_menu())
    elif text == "🔍 Пошук":
        context.user_data['search_mode'] = True
        await update.message.reply_text("🔍 Введіть запит:", reply_markup=cancel_button())
    elif text == "💬 Чати":
        await update.message.reply_text("💬 Ваші чати\n\nПоки порожньо", reply_markup=main_menu())
    elif text == "👤 Профіль":
        await show_profile(update, context)
    elif text == "🛡️ Безпека":
        await update.message.reply_text("🛡️ Безпека", reply_markup=profile_menu())
    elif text == "ℹ️ Про сервіс":
        await update.message.reply_text("Ukraine Market", reply_markup=main_menu())
    elif context.user_data.get('search_mode'):
        results = search_goods(text)
        context.user_data['search_mode'] = False
        if results:
            await update.message.reply_text(f"🔍 Знайдено {len(results)} товарів:")
            for item in results[:5]:
                msg = f"*{item['title']}*\n💰 {item['price']}\n📍 {item['city']}"
                if item['photos']:
                    await update.message.reply_photo(photo=item['photos'].split(',')[0], caption=msg, parse_mode="Markdown", reply_markup=listing_buttons(item['id'], item['user_id']))
                else:
                    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=listing_buttons(item['id'], item['user_id']))
        else:
            await update.message.reply_text(f"За запитом '{text}' нічого не знайдено", reply_markup=main_menu())
    elif text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())

async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    stats = get_user_stats(update.effective_user.id)
    user = get_user(update.effective_user.id)
    await update.message.reply_text(
        f"👤 *{user.get('first_name')}*\n⭐ Рейтинг: {stats['rating']}\n📍 Місто: {stats['city']}\n📱 Телефон: {stats['phone'] or 'не вказано'}",
        parse_mode="Markdown",
        reply_markup=profile_menu()
    )

# ========== ОБРОБНИКИ ПРОФІЛЮ ==========
async def handle_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "profile_edit":
        await query.message.reply_text("🏙️ Введіть ваше місто:", reply_markup=cancel_button())
        context.user_data['waiting_for_city'] = True
    elif query.data == "profile_stats":
        stats = get_user_stats(query.from_user.id)
        await smart_edit(query, f"📊 Статистика\n⭐ {stats['rating']}\n📦 {stats['sold']}\n🛒 {stats['bought']}", profile_menu())
    elif query.data == "profile_my_goods":
        await show_my_goods(update, context)

async def city_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('waiting_for_city'):
        city = update.message.text
        if city == "❌ Скасувати":
            await update.message.reply_text("Скасовано", reply_markup=main_menu())
        else:
            conn = sqlite3.connect(DB_NAME)
            c = conn.cursor()
            c.execute("UPDATE users SET city = ? WHERE id = ?", (city, update.effective_user.id))
            conn.commit()
            conn.close()
            await update.message.reply_text(f"✅ Місто збережено: {city}", reply_markup=main_menu())
        context.user_data.pop('waiting_for_city', None)
        return True
    return False

# ========== ОБРОБНИКИ ТОВАРІВ ==========
async def show_catalog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    category = query.data.replace("goods_", "")
    goods = get_goods(category if category != "Всі" else None)
    if not goods:
        await smart_edit(query, f"📭 Категорія '{category}' порожня", goods_menu())
        return
    await smart_edit(query, f"📦 *{category}*", None)
    for item in goods[:5]:
        msg = f"*{item['title']}*\n💰 {item['price']}\n📍 {item['city']}"
        if item['photos']:
            await query.message.reply_photo(photo=item['photos'].split(',')[0], caption=msg, parse_mode="Markdown")
        else:
            await query.message.reply_text(msg, parse_mode="Markdown")
    await query.message.reply_text("⬅️ Виберіть категорію", reply_markup=goods_menu())

async def show_my_goods(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM goods WHERE user_id = ? AND status='active'", (query.from_user.id,))
    goods = [dict(row) for row in c.fetchall()]
    conn.close()
    if not goods:
        await smart_edit(query, "📦 У вас немає активних оголошень", profile_menu())
        return
    for item in goods:
        msg = f"*{item['title']}*\n💰 {item['price']}\n📍 {item['city']}"
        await query.message.reply_text(msg, parse_mode="Markdown")

async def contact_seller(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data.split("_")
    listing_id = int(data[1])
    seller_id = int(data[2])
    buyer_id = query.from_user.id
    if buyer_id == seller_id:
        await smart_edit(query, "❌ Не можна написати собі", None)
        return
    good = get_goods_by_id(listing_id)
    seller = get_user(seller_id)
    await query.edit_message_reply_markup(reply_markup=None)
    await query.message.reply_text(
        f"✅ *Контакт створено!*\n\n📌 {good['title']}\n💰 {good['price']}\n📱 Телефон продавця: {seller.get('phone', 'не вказано')}",
        parse_mode="Markdown"
    )

# ========== FSM: ДОДАВАННЯ ТОВАРУ ==========
async def start_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = get_user(query.from_user.id)
    if not user or not user.get('phone'):
        await smart_edit(query, "📱 Введіть номер телефону:\n+380501234567", cancel_button())
        return PHONE_STEP
    context.user_data.clear()
    await smart_edit(query, "📝 *Крок 1/6: Введіть назву товару*", cancel_button())
    return TITLE

async def register_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text
    if phone == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    phone_clean = re.sub(r'\D', '', phone)
    if len(phone_clean) == 9:
        phone_clean = '+38' + phone_clean
    else:
        await update.message.reply_text("❌ Введіть: 0681234567")
        return PHONE_STEP
    save_user(update.effective_user.id, update.effective_user.username, update.effective_user.first_name, phone_clean)
    await update.message.reply_text(f"✅ Реєстрація завершена!\n📱 {phone_clean}")
    await update.message.reply_text("📝 *Крок 1/6: Назва товару*", reply_markup=cancel_button())
    return TITLE

async def add_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    context.user_data['title'] = update.message.text
    await update.message.reply_text("📂 *Крок 2/6: Оберіть категорію*", reply_markup=goods_menu())
    return CATEGORY_STEP

async def add_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['category'] = query.data.replace("goods_", "")
    await smart_edit(query, f"✅ Категорія: {context.user_data['category']}\n\n📝 *Крок 3/6: Введіть опис*", cancel_button())
    return DESC_STEP

async def add_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    context.user_data['description'] = update.message.text
    await update.message.reply_text("💰 *Крок 4/6: Введіть ціну*", reply_markup=cancel_button())
    return PRICE_STEP

async def add_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    context.user_data['price'] = update.message.text
    await update.message.reply_text("📍 *Крок 5/6: Введіть місто*", reply_markup=cancel_button())
    return CITY_STEP

async def add_city(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    context.user_data['city'] = update.message.text
    await update.message.reply_text("📸 *Крок 6/6: Додайте фото* (напишіть 'готово')", reply_markup=cancel_button())
    return PHOTOS_STEP

async def add_photos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photos = context.user_data.get('photos', [])
    if update.message.text == "❌ Скасувати":
        await update.message.reply_text("Скасовано", reply_markup=main_menu())
        return ConversationHandler.END
    if update.message.photo:
        photos.append(update.message.photo[-1].file_id)
        context.user_data['photos'] = photos
        await update.message.reply_text(f"📸 Фото {len(photos)}. Надішліть ще або 'готово'")
        return PHOTOS_STEP
    elif update.message.text and update.message.text.lower() == "готово":
        if not photos:
            await update.message.reply_text("❌ Додайте хоча б одне фото!")
            return PHOTOS_STEP
        user = get_user(update.effective_user.id)
        info = context.user_data
        await update.message.reply_text(
            f"✅ *Перевірте оголошення:*\n\n📌 {info.get('title')}\n💰 {info.get('price')}\n📍 {info.get('city')}\n📝 {info.get('description')}\n📱 {user.get('phone', 'немає')}\n\nВсе вірно?",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Опублікувати", callback_data="publish_yes")],
                [InlineKeyboardButton("✏️ Редагувати", callback_data="publish_edit")],
                [InlineKeyboardButton("❌ Скасувати", callback_data="cancel_publish")]
            ])
        )
        return CONFIRM_STEP
    else:
        await update.message.reply_text("📸 Надішліть фото або 'готово'")
        return PHOTOS_STEP

async def publish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "publish_yes":
        user = get_user(query.from_user.id)
        info = context.user_data
        save_goods(query.from_user.id, info.get('title'), info.get('category'), 
                   info.get('price'), info.get('description'), info.get('city'), 
                   info.get('photos', []), user.get('phone', ''))
        await smart_edit(query, "✅ *Оголошення опубліковано!*", main_menu())
        context.user_data.clear()
        return ConversationHandler.END
    else:
        await smart_edit(query, "Скасовано", main_menu())
        context.user_data.clear()
        return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Скасовано", reply_markup=main_menu())
    return ConversationHandler.END

# ========== НАВІГАЦІЯ ==========
async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.message.reply_text("🏠 Головне меню:", reply_markup=main_menu())

async def back_to_goods(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await smart_edit(query, "📦 Категорії:", goods_menu())

async def back_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.message.delete()
    await query.message.reply_text("🏠 Головне меню:", reply_markup=main_menu())

# ========== ОБРОБНИК ПОМИЛОК ==========
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print(f"❌ ПОМИЛКА: {context.error}")

# ========== ЗАПУСК ==========
def main():
    fix_database()
    init_db()
    
    # Запуск API в окремому потоці
    api_thread = threading.Thread(target=run_api, daemon=True)
    api_thread.start()
    
    app = Application.builder().token(TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    
    goods_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_add, pattern="^add_goods$")],
        states={
            PHONE_STEP: [MessageHandler(filters.TEXT & ~filters.COMMAND, register_phone)],
            TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_title)],
            CATEGORY_STEP: [CallbackQueryHandler(add_category, pattern="^goods_")],
            DESC_STEP: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_description)],
            PRICE_STEP: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_price)],
            CITY_STEP: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_city)],
            PHOTOS_STEP: [MessageHandler(filters.PHOTO | filters.TEXT, add_photos)],
            CONFIRM_STEP: [CallbackQueryHandler(publish, pattern="^(publish_|cancel_publish)")],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(goods_conv)
    
    app.add_handler(CallbackQueryHandler(show_catalog, pattern="^goods_"))
    app.add_handler(CallbackQueryHandler(handle_profile, pattern="^profile_"))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back_to_menu$"))
    app.add_handler(CallbackQueryHandler(back_to_goods, pattern="^back_to_goods$"))
    app.add_handler(CallbackQueryHandler(back_button, pattern="^back$"))
    app.add_handler(CallbackQueryHandler(contact_seller, pattern="^contact_"))
    
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, city_input_handler), group=1)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_handler), group=2)
    app.add_handler(MessageHandler(filters.PHOTO, lambda u, c: u.message.reply_text("📸 Використайте кнопку 'Додати'")), group=3)
    
    app.add_error_handler(error_handler)
    
    print("🚀 Ukraine Market Bot запущено!")
    print("✅ API сервер запущено на порту 5000")
    app.run_polling()

if __name__ == "__main__":
    main()