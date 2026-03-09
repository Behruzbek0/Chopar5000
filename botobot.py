import asyncio
import os
import shutil
import re
import uuid
import logging
import ssl
from urllib.parse import urljoin, urlparse
import aiohttp
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import FSInputFile
from aiogram.enums import ParseMode

# =========================================================
# KONFIGURATSIYA (FAQAT KLONLASH UCHUN)
# =========================================================

BOT_TOKEN = "8629573751:AAEE2chO2f_VYoSOBXECjnTtSVcmr6ccHUk"
DOWNLOAD_BASE = "bot_downloads"

# Xatoliklarni terminalda ko'rish uchun loglarni yoqamiz
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# =========================================================
# ASYNCHRONOUS WEB CLONER ENGINE (XATOSIZ)
# =========================================================

class UltraCloner:
    def __init__(self, url, user_id):
        self.url = url
        self.user_id = user_id
        self.domain = urlparse(url).netloc
        self.request_id = str(uuid.uuid4())[:8]
        self.folder_path = os.path.join(DOWNLOAD_BASE, f"{user_id}_{self.request_id}")

    async def download_file(self, session, url, dest_folder):
        """Faylni yuklab olish va saqlash"""
        try:
            async with session.get(url, timeout=15) as response:
                if response.status == 200:
                    content = await response.read()
                    parsed = urlparse(url)
                    filename = os.path.basename(parsed.path)
                    if not filename or "." not in filename:
                        filename = f"file_{uuid.uuid4().hex[:5]}"
                    
                    filename = re.sub(r'[\\/*?:"<>|]', "", filename)
                    save_path = os.path.join(self.folder_path, dest_folder, filename)
                    
                    os.makedirs(os.path.dirname(save_path), exist_ok=True)
                    with open(save_path, 'wb') as f:
                        f.write(content)
                    return f"{dest_folder}/{filename}"
        except Exception as e:
            logging.warning(f"Fayl yuklanmadi: {url} | Xato: {e}")
            return None

    async def process(self):
        """Asosiy klonlash jarayoni"""
        os.makedirs(self.folder_path, exist_ok=True)
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        
        # SSL sertifikat tekshiruvini o'chiramiz (ba'zi mahalliy kompyuterlarda xato bermasligi uchun)
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE

        async with aiohttp.ClientSession(headers=headers, connector=aiohttp.TCPConnector(ssl=ssl_context)) as session:
            try:
                async with session.get(self.url, timeout=20) as response:
                    if response.status != 200:
                        return None, f"Saytga ulanib bo'lmadi. Status kod: {response.status}"
                    html = await response.text()
            except Exception as e:
                logging.error(f"Asosiy sahifani yuklashda xato: {e}")
                return None, f"Sayt ishlamayapti yoki bloklangan: {str(e)}"

            soup = BeautifulSoup(html, 'html.parser')
            tasks = []
            
            mapping = {
                'img': ('src', 'images'),
                'link': ('href', 'css'),
                'script': ('src', 'js')
            }

            for tag, (attr, folder) in mapping.items():
                for element in soup.find_all(tag):
                    link = element.get(attr)
                    if not link: continue
                    
                    full_url = urljoin(self.url, link)
                    tasks.append(self.download_file(session, full_url, folder))
                    
                    fname = os.path.basename(urlparse(full_url).path)
                    if fname:
                        # Faqat yaroqsiz belgilarni olib tashlaymiz
                        clean_fname = re.sub(r'[\\/*?:"<>|]', "", fname)
                        if clean_fname:
                            element[attr] = f"{folder}/{clean_fname}"

            # Fayllarni parallel yuklash
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

            # index.html ni saqlash
            with open(os.path.join(self.folder_path, "index.html"), "w", encoding="utf-8") as f:
                f.write(soup.prettify())

        # ZIP Arxivlash
        zip_base = os.path.join(DOWNLOAD_BASE, f"{self.domain}_{self.request_id}")
        shutil.make_archive(zip_base, 'zip', self.folder_path)
        shutil.rmtree(self.folder_path)
        
        return f"{zip_base}.zip", None

# =========================================================
# BOT HANDLERLARI
# =========================================================

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        f"👋 **Salom! Men veb-saytlarni ko'chirib beruvchi botman.**\n\n"
        f"🛠 **Mendan qanday foydalanish kerak?**\n"
        f"1️⃣ Menga birorta sayt manzilini yuboring (Masalan: `https://kun.uz` yoki `https://google.com`).\n"
        f"2️⃣ Men o'sha saytga kirib, uning barcha kodlarini (HTML, CSS, JS, Rasmlar) yuklab olaman.\n"
        f"3️⃣ Barchasini bitta tayyor ZIP arxivga joylab, sizga tashlab beraman.\n\n"
        f"👇 *Qani, ishni boshlash uchun biron sayt ssilkasini yuboring!*",
        parse_mode=ParseMode.MARKDOWN
    )

@dp.message(F.text.regexp(r'^https?://.*'))
async def handle_url(message: types.Message):
    url = message.text.strip()
    status_msg = await message.answer("🛠 **Ultra-skanerlash boshlandi...** Iltimos biroz kuting.")
    
    await bot.send_chat_action(message.chat.id, "upload_document")
    
    cloner = UltraCloner(url, message.from_user.id)
    zip_file, error = await cloner.process()
    
    if error:
        await status_msg.edit_text(f"❌ **Xatolik:**\n{error}")
        return

    try:
        if zip_file and os.path.exists(zip_file):
            await message.reply_document(
                FSInputFile(zip_file),
                caption=f"✅ **Sayt muvaffaqiyatli yuklandi!**\n🌐 Domain: `{cloner.domain}`"
            )
            await status_msg.delete()
        else:
            await status_msg.edit_text("❌ Arxiv yaratishda noma'lum xato yuz berdi.")
    except Exception as e:
        logging.error(f"Fayl yuborishda xato: {e}")
        await message.answer(f"❌ Telegram faylni qabul qilmadi. Xato: {e}")
    finally:
        if zip_file and os.path.exists(zip_file):
            os.remove(zip_file)

@dp.message(F.text)
async def fallback_handler(message: types.Message):
    """Ssilka bo'lmagan oddiy yozuvlarga javob"""
    await message.reply(
        "🤖 **Men hozir faqat saytlarni ko'chirishga sozlanganman.**\n\n"
        "Iltimos, menga oddiy so'z emas, sayt manzilini yuboring (Manzil `https://` bilan boshlanishi kerak).\n"
        "Masalan: `https://yandex.ru`"
    )

# =========================================================
# MAIN LOOP
# =========================================================

async def main():
    if not os.path.exists(DOWNLOAD_BASE):
        os.makedirs(DOWNLOAD_BASE)
        
    logging.info("Telegram serveridagi eski xabarlar tozalanmoqda...")
    # Eng muhim tuzatish: Bot tiqilib qolmasligi uchun eski xabarlarni o'chirish
    await bot.delete_webhook(drop_pending_updates=True)
    
    logging.info("🚀 Bot muvaffaqiyatli ishga tushdi!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        # Windows kompyuterlarda asyncio xatolarini oldini olish
        if os.name == 'nt':
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Bot to'xtatildi.")