import os
import re
from datetime import datetime, timedelta
from flask import Flask, request
from telegram import Bot, Update, ChatPermissions
from telegram.ext import Dispatcher, MessageHandler, Filters, CommandHandler, CallbackContext, JobQueue

# --- Config ---
TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise ValueError("BOT_TOKEN nu este setat!")

LOG_CHAT_ID = os.environ.get("LOG_CHAT_ID")  # optional pentru log
PORT = int(os.environ.get("PORT", 4000))

bot = Bot(TOKEN)
dp = Dispatcher(bot, None, workers=0)
job_queue = JobQueue()
job_queue.start()

app = Flask(__name__)

# --- Anti-spam ---
link_pattern = re.compile(r'https?://|www\.')

def anti_spam(update: Update, context: CallbackContext):
    msg = update.message
    if msg and link_pattern.search(msg.text):
        try:
            bot.delete_message(chat_id=msg.chat.id, message_id=msg.message_id)
            # Restricție temporară: 1h (3600 secunde)
            bot.restrict_chat_member(
                chat_id=msg.chat.id,
                user_id=msg.from_user.id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=datetime.utcnow() + timedelta(hours=1)
            )
            bot.send_message(chat_id=msg.chat.id,
                             text=f"⚠️ {msg.from_user.first_name}, link-urile nu sunt permise și ai fost restricționat 1h!")
            if LOG_CHAT_ID:
                bot.send_message(LOG_CHAT_ID, 
                                 text=f"[LOG] {msg.from_user.first_name} ({msg.from_user.id}) a fost restricționat temporar 1h pentru link în {msg.chat.title}")
        except Exception as e:
            print("Eroare anti-spam:", e)

dp.add_handler(MessageHandler(Filters.text & ~Filters.command, anti_spam))

# --- Comenzi Admin ---
welcome_text = "Bine ai venit în grup!"  # default
rules_text = "Regulile grupului: ..."     # default

def set_welcome(update: Update, context: CallbackContext):
    global welcome_text
    if not update.message.from_user.id in [admin.user.id for admin in bot.get_chat_administrators(update.message.chat.id)]:
        return
    welcome_text = " ".join(context.args)
    update.message.reply_text(f"Textul de bun venit a fost setat: {welcome_text}")

def set_rules(update: Update, context: CallbackContext):
    global rules_text
    if not update.message.from_user.id in [admin.user.id for admin in bot.get_chat_administrators(update.message.chat.id)]:
        return
    rules_text = " ".join(context.args)
    update.message.reply_text(f"Textul regulilor a fost setat: {rules_text}")

def ban(update: Update, context: CallbackContext):
    if not update.message.from_user.id in [admin.user.id for admin in bot.get_chat_administrators(update.message.chat.id)]:
        return
    if not context.args:
        update.message.reply_text("Usage: /ban @username")
        return
    username = context.args[0].replace("@", "")
    try:
        member = bot.get_chat_member(update.message.chat.id, username)
        bot.kick_chat_member(update.message.chat.id, member.user.id)
        update.message.reply_text(f"{username} a fost banat permanent!")
        if LOG_CHAT_ID:
            bot.send_message(LOG_CHAT_ID, f"[LOG] {username} a fost banat permanent în {update.message.chat.title}")
    except Exception as e:
        update.message.reply_text(f"Eroare: {e}")

def unban(update: Update, context: CallbackContext):
    if not update.message.from_user.id in [admin.user.id for admin in bot.get_chat_administrators(update.message.chat.id)]:
        return
    if not context.args:
        update.message.reply_text("Usage: /unban @username")
        return
    username = context.args[0].replace("@", "")
    try:
        member = bot.get_chat_member(update.message.chat.id, username)
        bot.unban_chat_member(update.message.chat.id, member.user.id)
        update.message.reply_text(f"{username} a fost deblocat!")
    except Exception as e:
        update.message.reply_text(f"Eroare: {e}")

dp.add_handler(CommandHandler("ban", ban))
dp.add_handler(CommandHandler("unban", unban))
dp.add_handler(CommandHandler("setwelcome", set_welcome))
dp.add_handler(CommandHandler("setrules", set_rules))

# --- Welcome new members ---
def welcome(update: Update, context: CallbackContext):
    for new_member in update.message.new_chat_members:
        bot.send_message(chat_id=update.message.chat.id, text=welcome_text.replace("{user}", new_member.first_name))

dp.add_handler(MessageHandler(Filters.status_update.new_chat_members, welcome))

# --- Periodic rules message ---
def send_rules(context: CallbackContext):
    chats = context.job.context
    for chat_id in chats:
        bot.send_message(chat_id=chat_id, text=rules_text)

def start_periodic(update: Update, context: CallbackContext):
    if not update.message.from_user.id in [admin.user.id for admin in bot.get_chat_administrators(update.message.chat.id)]:
        return
    interval_hours = int(context.args[0]) if context.args else 2
    context.job_queue.run_repeating(send_rules, interval=interval_hours*3600, first=0, context=[update.message.chat_id])
    update.message.reply_text(f"Mesaj regulile grupului va fi trimis la fiecare {interval_hours} ore!")

dp.add_handler(CommandHandler("startrules", start_periodic, pass_job_queue=True))

# --- Webhook ---
@app.route(f"/{TOKEN}", methods=["POST"])
def webhook():
    update = Update.de_json(request.get_json(force=True), bot)
    dp.process_update(update)
    return "ok"

# --- Run Flask ---
app.run(host="0.0.0.0", port=PORT)
