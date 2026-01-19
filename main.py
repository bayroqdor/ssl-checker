import asyncio
import ssl
import socket
import logging
import sqlite3
import os
import sys
from datetime import datetime
from urllib.parse import urlparse

# Tashqi kutubxonalar
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Vaqt zonasi uchun (Toshkent vaqti aniq bo'lishi uchun)
try:
    import pytz
    TIMEZONE = pytz.timezone('Asia/Tashkent')
except ImportError:
    # Agar pytz bo'lmasa, server vaqti ishlatiladi
    TIMEZONE = None

# --- KONFIGURATSIYA ---
# Tokenni environmentdan olamiz (xavfsizlik uchun)
BOT_TOKEN = os.getenv("BOT_TOKEN")
DB_NAME = "domains.db"
# Ogohlantirish kunlari
ALERT_DAYS = [30, 20, 10, 3, 2, 1] 

# Loglarni sozlash
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

# Token tekshiruvi
if not BOT_TOKEN:
    logging.critical("BOT_TOKEN topilmadi! .env faylni tekshiring.")
    sys.exit(1)

# Bot va Dispatcher
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
scheduler = AsyncIOScheduler()

# --- BAZA BILAN ISHLASH (SQLite) ---
def db_init():
    """Bazani va jadvalni yaratish"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS monitoring 
                 (domain TEXT, chat_id INTEGER, added_date TEXT, UNIQUE(domain, chat_id))''')
    conn.commit()
    conn.close()

def db_add_domain(domain, chat_id):
    """Domenni bazaga qo'shish"""
    try:
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()
        c.execute("INSERT INTO monitoring (domain, chat_id, added_date) VALUES (?, ?, ?)", 
                  (domain, chat_id, datetime.now().strftime("%Y-%m-%d")))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def db_del_domain(domain, chat_id):
    """Domenni bazadan o'chirish"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM monitoring WHERE domain=? AND chat_id=?", (domain, chat_id))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

def db_get_all_domains():
    """Barcha domenlarni olish (Scheduler uchun)"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT domain, chat_id FROM monitoring")
    rows = c.fetchall()
    conn.close()
    return rows

def db_get_chat_domains(chat_id):
    """Faqat bitta guruhga tegishli domenlarni olish (/list uchun)"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT domain FROM monitoring WHERE chat_id=?", (chat_id,))
    rows = c.fetchall()
    conn.close()
    return [row[0] for row in rows]

# --- YORDAMCHI FUNKSIYALAR ---
def clean_domain(text):
    """URL dan toza domenni ajratib olish"""
    text = text.strip().lower()
    if not text.startswith("http"):
        text = "http://" + text
    try:
        parsed = urlparse(text)
        return parsed.netloc or parsed.path
    except:
        return text

def get_ssl_expiry_date(hostname):
    """SSL sertifikat muddatini aniqlash"""
    ssl_date_fmt = r'%b %d %H:%M:%S %Y %Z'
    context = ssl.create_default_context()
    
    # Soket yaratish
    conn = context.wrap_socket(
        socket.socket(socket.AF_INET),
        server_hostname=hostname,
    )
    conn.settimeout(5.0)

    try:
        conn.connect((hostname, 443))
        ssl_info = conn.getpeercert()
        
        # Sanani olish
        expire_str = ssl_info['notAfter']
        expire_date = datetime.strptime(expire_str, ssl_date_fmt)
        
        # Kim berganini olish
        issuer = dict(x[0] for x in ssl_info['issuer'])
        issuer_name = issuer.get('organizationName') or issuer.get('commonName') or "Noma'lum"
        
        return expire_date, issuer_name
    except Exception as e:
        return None, str(e)
    finally:
        conn.close()

# --- COMMAND HANDLERS ---

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.reply(
        "👋 <b>SSL Monitoring Botiga xush kelibsiz!</b>\n\n"
        "Men sizning saytlaringiz SSL sertifikatini kuzatib boraman va tugashiga oz qolganda ogohlantiraman.\n\n"
        "<b>Buyruqlar:</b>\n"
        "➕ `/add site.uz` - Monitoringga qo'shish\n"
        "➖ `/del site.uz` - O'chirish\n"
        "📋 `/list` - Ro'yxatni ko'rish\n"
        "🔍 `/ssl site.uz` - Bir martalik tekshiruv",
        parse_mode="HTML"
    )

@dp.message(Command("add"))
async def cmd_add(message: Message, command: CommandObject):
    if not command.args:
        await message.reply("Iltimos, domenni kiriting. Masalan: `/add my.gov.uz`")
        return
    
    domain = clean_domain(command.args)
    
    # Avval tekshirib ko'ramiz, ishlaydigan domenmi?
    msg = await message.reply(f"🔄 `{domain}` tekshirilmoqda...")
    expiry, _ = get_ssl_expiry_date(domain)
    
    if not expiry:
        await msg.edit_text(f"❌ `{domain}` ga ulanib bo'lmadi yoki SSL sertifikati yo'q.")
        return

    if db_add_domain(domain, message.chat.id):
        await msg.edit_text(f"✅ `{domain}` monitoringga qo'shildi!\nHar kuni ertalab tekshirib turaman.")
    else:
        await msg.edit_text(f"ℹ️ `{domain}` allaqachon ro'yxatda bor.")

@dp.message(Command("del"))
async def cmd_del(message: Message, command: CommandObject):
    if not command.args:
        await message.reply("O'chirish uchun domenni yozing: `/del site.uz`")
        return
    
    domain = clean_domain(command.args)
    
    if db_del_domain(domain, message.chat.id):
        await message.reply(f"🗑 `{domain}` monitoringdan olib tashlandi.")
    else:
        await message.reply(f"❌ `{domain}` ro'yxatda topilmadi.")

@dp.message(Command("list"))
async def cmd_list(message: Message):
    domains = db_get_chat_domains(message.chat.id)
    if not domains:
        await message.reply("📭 Sizda hech qanday domen kuzatilmayapti.")
        return
    
    text = "📋 <b>Sizning domenlaringiz:</b>\n\n"
    for d in domains:
        text += f"🔹 `{d}`\n"
    await message.reply(text, parse_mode="HTML")

@dp.message(Command("ssl"))
async def cmd_check_ssl(message: Message, command: CommandObject):
    if not command.args:
        await message.reply("Tekshirish uchun domen yozing: `/ssl google.com`")
        return
    
    domain = clean_domain(command.args)
    msg = await message.reply(f"🔎 `{domain}` tekshirilmoqda...")
    
    expiry, issuer = get_ssl_expiry_date(domain)
    
    if expiry:
        days = (expiry - datetime.utcnow()).days
        if days > 30: icon = "✅"
        elif days > 7: icon = "⚠️"
        else: icon = "🚨"
        
        await msg.edit_text(
            f"{icon} <b>SSL Holati: {domain}</b>\n\n"
            f"📅 Tugash: {expiry.strftime('%Y-%m-%d')}\n"
            f"⏳ Qolgan: <b>{days} kun</b>\n"
            f"🏢 Beruvchi: {issuer}", 
            parse_mode="HTML"
        )
    else:
        await msg.edit_text(f"❌ Xatolik: {issuer}")

# --- BACKGROUND TASK ---
async def daily_ssl_check():
    logging.info("Running daily SSL check...")
    all_records = db_get_all_domains()
    
    for domain, chat_id in all_records:
        expiry, _ = get_ssl_expiry_date(domain)
        
        if expiry:
            remaining = expiry - datetime.utcnow()
            days_left = remaining.days
            
            # Agar kunlar soni biz belgilagan ro'yxatda bo'lsa
            if days_left in ALERT_DAYS or days_left <= 0:
                # Xabar statusi
                if days_left > 7:
                    status = "⚠️ DIQQAT: SSL sertifikati tugamoqda"
                    color = "🟡"
                elif days_left > 0:
                    status = "🚨 SHOSHILINCH: SSL TUGAMOQDA!"
                    color = "🔴"
                else:
                    status = "☠️ ALARM: SSL MUDDATI O'TIB KETDI!"
                    color = "⚫️"

                msg_text = (
                    f"{color} <b>{status}</b>\n\n"
                    f"🌐 Sayt: `{domain}`\n"
                    f"⏳ Qolgan vaqt: <b>{days_left} kun</b>\n"
                    f"📅 Tugash sanasi: {expiry.strftime('%Y-%m-%d')}"
                )
                
                try:
                    await bot.send_message(chat_id, msg_text, parse_mode="HTML")
                except Exception as e:
                    logging.error(f"Xabar yuborishda xatolik ({domain} -> {chat_id}): {e}")
                    # Agar bot guruhdan chiqarilgan bo'lsa, bazadan o'chirib tashlash mantig'ini
                    # shu yerga qo'shish mumkin (ixtiyoriy)
        
        await asyncio.sleep(1) # Serverni yuklamaslik uchun pauza

async def main():
    # Bazani ishga tushirish
    db_init()
    
    # Scheduler: Har kuni soat 09:00 da (Toshkent vaqti bilan)
    # Agar timezone ishlamasa, server vaqtidan foydalanadi
    scheduler.add_job(daily_ssl_check, 'cron', hour=9, minute=0, timezone=TIMEZONE)
    scheduler.start()
    
    logging.info("Bot ishga tushdi...")
    # Pollingni boshlash
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())