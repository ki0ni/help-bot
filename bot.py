import os
import re
import html
import time
import threading
import telebot
from telebot import types, util

# ================= НАСТРОЙКИ =================
# Токен берётся из переменной BOT_TOKEN (поле "Bot Token" на Bothost.ru).
# Запасной вариант вписан ниже. Так как токен был показан в чате,
# лучше перевыпустить его в @BotFather (/revoke) и задать новый через переменную.
TOKEN = (
    os.environ.get("BOT_TOKEN")
    or os.environ.get("TOKEN")
    or "9049829811:AAFwMdZ1gO9n-tDtCZXNQqjXIiNnUpGJB2g"
)

# Админ-группа, куда приходят жалобы (бот должен быть в ней участником/админом)
ADMIN_GROUP_ID = -1005970240034

RULES_URL = "https://t.me/rulesninecore/7"
CONTACT_URL = "https://t.me/ninecoreHELP_bot"

RULES_TEXT = (
    "Помните! Незнание правил не освобождает вас от ответственности, "
    "прочитайте их, прежде чем общаться в комментариях, при замеченных вами "
    "нарушениях можете связаться с администрацией в этом боте"
)

# Пауза между жалобами от одного человека (сек.)
COMPLAINT_COOLDOWN = 10
# =============================================

bot = telebot.TeleBot(TOKEN)
BOT_ID = bot.get_me().id

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PHOTO_PATH = os.path.join(BASE_DIR, "rules.jpg")
PHOTO_FILE_ID = None  # запоминаем после первой отправки, чтобы не грузить файл каждый раз

seen_albums = set()
last_complaint = {}
complaint_map = {}  # id сообщения в админ-группе -> id автора жалобы
counter_lock = threading.Lock()
complaint_counter = 0


# ================= ВСПОМОГАТЕЛЬНОЕ =================
def reply_kwargs(message_id):
    """Совместимость со старыми и новыми версиями pyTelegramBotAPI."""
    if hasattr(types, "ReplyParameters"):
        return {"reply_parameters": types.ReplyParameters(message_id=message_id)}
    return {"reply_to_message_id": message_id}


def rules_kb():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("правила", url=RULES_URL),
        types.InlineKeyboardButton("связь с администрацией", url=CONTACT_URL),
    )
    return kb


def is_admin(message):
    """Админ ли автор сообщения в админ-группе."""
    # Анонимный админ (пишет от имени группы)
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    try:
        member = bot.get_chat_member(message.chat.id, message.from_user.id)
        return member.status in ("administrator", "creator")
    except Exception as e:
        print(f"Не удалось проверить админа: {e}")
        return False


# ================= ПРАВИЛА ПОД ПОСТАМИ КАНАЛА =================
def is_auto_forward(m):
    """Автопересылка поста канала в группу обсуждения."""
    if m.chat.type not in ("group", "supergroup"):
        return False
    if getattr(m, "is_automatic_forward", False):
        return True
    return bool(m.from_user and m.from_user.id == 777000)


@bot.message_handler(func=is_auto_forward, content_types=util.content_type_media)
def post_rules(message):
    global PHOTO_FILE_ID

    # Альбом из нескольких фото приходит несколькими сообщениями, отвечаем один раз
    gid = message.media_group_id
    if gid:
        if gid in seen_albums:
            return
        if len(seen_albums) > 500:
            seen_albums.clear()
        seen_albums.add(gid)

    kb = rules_kb()
    kwargs = reply_kwargs(message.message_id)

    try:
        if PHOTO_FILE_ID:
            bot.send_photo(message.chat.id, PHOTO_FILE_ID, caption=RULES_TEXT, reply_markup=kb, **kwargs)
        elif os.path.exists(PHOTO_PATH):
            with open(PHOTO_PATH, "rb") as f:
                sent = bot.send_photo(message.chat.id, f, caption=RULES_TEXT, reply_markup=kb, **kwargs)
            PHOTO_FILE_ID = sent.photo[-1].file_id
        else:
            bot.send_message(message.chat.id, RULES_TEXT, reply_markup=kb, **kwargs)
    except Exception as e:
        print(f"Не удалось отправить правила: {e}")


# ================= ОТВЕТ АДМИНА НА ЖАЛОБУ =================
def _is_admin_reply(m):
    if m.chat.id != ADMIN_GROUP_ID or not m.reply_to_message:
        return False
    if m.content_type == "text" and m.text.startswith("/"):
        return False
    return True


@bot.message_handler(func=_is_admin_reply, content_types=util.content_type_media)
def admin_reply(message):
    replied = message.reply_to_message

    target = complaint_map.get(replied.message_id)
    if target is None and replied.from_user and replied.from_user.id == BOT_ID and replied.text:
        found = re.search(r"ID:\s*(\d+)", replied.text)
        if found:
            target = int(found.group(1))
    if target is None:
        return

    if not is_admin(message):
        return

    try:
        bot.send_message(target, "💬 <b>Ответ администрации:</b>", parse_mode="HTML")
        bot.copy_message(target, message.chat.id, message.message_id)
        bot.reply_to(message, "✅ Отправлено автору жалобы.")
    except Exception as e:
        bot.reply_to(message, f"⚠️ Не удалось доставить (возможно, человек заблокировал бота): {e}")


# ================= ЛИЧКА: /start и ЖАЛОБЫ =================
@bot.message_handler(commands=["id"])
def get_chat_id(message):
    bot.reply_to(
        message,
        f"ID этого чата: <code>{message.chat.id}</code>\n"
        f"Твой личный ID: <code>{message.from_user.id}</code>",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["start"], func=lambda m: m.chat.type == "private")
def cmd_start(message):
    bot.send_message(
        message.chat.id,
        "<b>Привет! Это бот связи с администрацией NineCore 🛡</b>\n\n"
        "Если заметил нарушение правил, просто напиши сюда сообщение:\n"
        "• кто нарушил (ник или ссылка на сообщение)\n"
        "• что случилось\n"
        "• по возможности скрин или видео\n\n"
        "Жалоба уйдёт админам, ответ придёт прямо сюда.\n"
        f'Правила: <a href="{RULES_URL}">читать</a>',
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@bot.message_handler(func=lambda m: m.chat.type == "private", content_types=util.content_type_media)
def receive_complaint(message):
    global complaint_counter

    if message.content_type == "text" and message.text.startswith("/"):
        return

    user = message.from_user
    now = time.time()
    last = last_complaint.get(user.id)
    if last and now - last < COMPLAINT_COOLDOWN:
        wait = int(COMPLAINT_COOLDOWN - (now - last)) + 1
        bot.send_message(message.chat.id, f"⏳ Подожди ещё {wait} сек. перед следующим сообщением.")
        return

    with counter_lock:
        complaint_counter += 1
        number = complaint_counter

    name = html.escape(user.first_name or "")
    uname = f"@{html.escape(user.username)}" if user.username else "нет username"
    header = (
        f"🚨 <b>Жалоба #{number}</b>\n"
        f"От: {name} ({uname})\n"
        f"ID: <code>{user.id}</code>\n\n"
        "↩️ Ответь реплаем на это или следующее сообщение, и ответ уйдёт автору."
    )

    try:
        head_msg = bot.send_message(ADMIN_GROUP_ID, header, parse_mode="HTML")
        copied = bot.copy_message(ADMIN_GROUP_ID, message.chat.id, message.message_id)
        complaint_map[head_msg.message_id] = user.id
        complaint_map[copied.message_id] = user.id
    except Exception as e:
        print(f"Ошибка отправки жалобы в админ-группу: {e}")
        bot.send_message(message.chat.id, "⚠️ Не получилось отправить жалобу. Попробуй ещё раз чуть позже.")
        return

    last_complaint[user.id] = now
    bot.send_message(
        message.chat.id,
        "✅ <b>Жалоба отправлена администрации.</b>\nОтвет придёт сюда.",
        parse_mode="HTML",
    )


print("Бот NineCore HELP запущен!")
bot.infinity_polling(skip_pending=False, timeout=20, long_polling_timeout=20)
