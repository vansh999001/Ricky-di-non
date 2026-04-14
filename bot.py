import sqlite3, qrcode, random, os, threading
from io import BytesIO
from datetime import datetime, timedelta
from flask import Flask
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ========== CONFIG ==========
BOT_TOKEN = "8627133333:AAEZt7gk-IaVYx2Rv1hqaqemTY07z89g1mY"
OWNER_ID = 8651588471
SUPPORT = "@TITANXSELLER"

# ========== DATABASE ==========
conn = sqlite3.connect('/tmp/escrow.db', check_same_thread=False)
conn.execute('''CREATE TABLE IF NOT EXISTS admins (aid INTEGER PRIMARY KEY, upi TEXT, name TEXT, keyword TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS payments (
    pid TEXT PRIMARY KEY, amount REAL, upi_id TEXT, upi_name TEXT, 
    status TEXT, requested_by INTEGER, requested_at TIMESTAMP, 
    chat_id INTEGER, message_id INTEGER
)''')
conn.commit()

def is_admin(uid):
    if uid == OWNER_ID:
        return True
    return conn.execute('SELECT 1 FROM admins WHERE aid=?', (uid,)).fetchone() is not None

def get_admin_by_keyword(keyword):
    return conn.execute('SELECT aid, upi, name FROM admins WHERE keyword=?', (keyword,)).fetchone()

def get_all_admins():
    return conn.execute('SELECT aid, upi, name, keyword FROM admins').fetchall()

def add_admin(aid, upi, name, keyword):
    conn.execute('INSERT OR REPLACE INTO admins VALUES (?,?,?,?)', (aid, upi, name, keyword))
    conn.commit()

def delete_admin(aid):
    conn.execute('DELETE FROM admins WHERE aid=?', (aid,))
    conn.commit()

def make_qr(upi, name, amt):
    qr = qrcode.make(f"upi://pay?pa={upi}&pn={name}&am={amt}&cu=INR")
    bio = BytesIO()
    qr.save(bio, 'PNG')
    bio.seek(0)
    return bio

app = Application.builder().token(BOT_TOKEN).build()

# ========== CHECK KAREGA SIRF ADMIN ALLOWED HAI ==========
async def check_admin(update, context):
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        # Agar admin nahi hai toh ye message bhej aur aage mat badhne de
        await update.message.reply_text("""❌ **ACCESS DENIED!**

This bot is only for admins.

Contact Owner: @TITANXSELLER

⚠️ You are not authorized to use this bot.""", parse_mode='Markdown')
        return False
    return True

# ========== START - Sirf Admin Dekh Sakta Hai ==========
async def start(update, context):
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text("""❌ **ACCESS DENIED!**

This bot is only for admins.

Contact Owner: @TITANXSELLER

⚠️ You are not authorized to use this bot.""", parse_mode='Markdown')
        return
    
    # Admin ka menu
    msg = f"""🔥 **TITAN ESCROW SERVICE** 🔥

✅ Welcome Admin!

📌 **GROUP COMMANDS:**
/pay keyword amount - Create payment request
Example: /pay vanshxpay 10000

📌 **ADMIN COMMANDS:**
/confirm ORDER_ID - Confirm payment
/cancel ORDER_ID - Cancel payment
/delpay ORDER_ID - Delete payment
/listadmins - List all admins

📞 {SUPPORT}"""
    
    if user_id == OWNER_ID:
        msg += """

👑 **OWNER COMMANDS:**
/addadmin id name upi keyword
/removeadmin id
/broadcast message
/stats"""
    
    await update.message.reply_text(msg, parse_mode='Markdown')

# ========== PAY COMMAND ==========
async def pay(update, context):
    if not await check_admin(update, context):
        return
    
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /pay keyword amount\nExample: /pay vanshxpay 10000")
        return
    
    keyword = args[0].lower()
    try:
        amount = float(args[1])
    except:
        await update.message.reply_text("❌ Invalid amount")
        return
    
    if amount < 10:
        await update.message.reply_text("❌ Min amount ₹10")
        return
    
    admin = get_admin_by_keyword(keyword)
    if not admin:
        await update.message.reply_text(f"❌ No admin found with keyword: {keyword}\n\nUse /listadmins to see available keywords")
        return
    
    admin_id, upi_id, upi_name = admin
    
    pid = f"ORD_{int(datetime.now().timestamp())}_{update.effective_user.id}"
    
    conn.execute('INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?)',
                 (pid, amount, upi_id, upi_name, 'pending', 
                  update.effective_user.id, datetime.now(), update.message.chat_id, None))
    conn.commit()
    
    msg = f"""**PAY ₹{amount:,.0f}**
**ORDER ID:** `{pid}`
**UPI NAME:** {upi_name}
**UPI ID:** `{upi_id}`

⚠️ PAY EXACT AMOUNT ONLY
LESS / EXTRA PAYMENT WILL NOT BE ACCEPTED

**SCAN THE QR AND PAY NOW**

❌ DON'T PAY IN DM OF ANY ADMIN
✅ CLONE ALERT – STAY SAFE

**TIME LEFT:** 10:00

---
✅ TO CONFIRM: /confirm {pid}
❌ TO CANCEL: /cancel {pid}"""
    
    qr = make_qr(upi_id, upi_name, amount)
    await update.message.reply_photo(qr, caption=msg, parse_mode='Markdown')

# ========== CONFIRM ==========
async def confirm(update, context):
    if not await check_admin(update, context):
        return
    
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /confirm ORDER_ID")
        return
    
    pid = context.args[0]
    payment = conn.execute('SELECT * FROM payments WHERE pid=?', (pid,)).fetchone()
    
    if not payment:
        await update.message.reply_text("❌ Payment request not found")
        return
    
    if payment[4] != 'pending':
        await update.message.reply_text(f"❌ Payment already {payment[4]}")
        return
    
    conn.execute('UPDATE payments SET status=? WHERE pid=?', ('confirmed', pid))
    conn.commit()
    
    await update.message.reply_text(f"✅ PAYMENT CONFIRMED!\n\nORDER ID: {pid}\nAmount: ₹{payment[1]:,.0f}")
    
    await context.bot.send_message(payment[5], f"""✅ AMOUNT RECEIVED!

ORDER ID: {pid}
Amount: ₹{payment[1]:,.0f}

Now continue your deal in private.
Support: {SUPPORT}""")

# ========== CANCEL ==========
async def cancel(update, context):
    if not await check_admin(update, context):
        return
    
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /cancel ORDER_ID")
        return
    
    pid = context.args[0]
    payment = conn.execute('SELECT * FROM payments WHERE pid=?', (pid,)).fetchone()
    
    if not payment:
        await update.message.reply_text("❌ Payment request not found")
        return
    
    if payment[4] != 'pending':
        await update.message.reply_text(f"❌ Payment already {payment[4]}")
        return
    
    conn.execute('UPDATE payments SET status=? WHERE pid=?', ('cancelled', pid))
    conn.commit()
    
    await update.message.reply_text(f"❌ PAYMENT CANCELLED!\n\nORDER ID: {pid}\nAmount: ₹{payment[1]:,.0f}")
    
    await context.bot.send_message(payment[5], f"❌ Payment cancelled!\nORDER ID: {pid}")

# ========== DELPAY ==========
async def delpay(update, context):
    if not await check_admin(update, context):
        return
    
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /delpay ORDER_ID")
        return
    
    pid = context.args[0]
    payment = conn.execute('SELECT * FROM payments WHERE pid=?', (pid,)).fetchone()
    
    if not payment:
        await update.message.reply_text("❌ Payment not found")
        return
    
    conn.execute('DELETE FROM payments WHERE pid=?', (pid,))
    conn.commit()
    await update.message.reply_text(f"✅ Payment {pid} deleted!")

# ========== ADD ADMIN (Owner Only) ==========
async def addadmin(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner can add admins!")
        return
    
    if len(context.args) < 4:
        await update.message.reply_text("/addadmin user_id upi_name upi_id keyword\nExample: /addadmin 123456789 Blackpay soumen12@fam vanshxpay")
        return
    
    aid = int(context.args[0])
    upi_name = context.args[1]
    upi_id = context.args[2]
    keyword = context.args[3].lower()
    
    add_admin(aid, upi_id, upi_name, keyword)
    await update.message.reply_text(f"✅ Admin added!\nName: {upi_name}\nKeyword: {keyword}\n\nUse: /pay {keyword} amount")

# ========== REMOVE ADMIN (Owner Only) ==========
async def removeadmin(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner can remove admins!")
        return
    
    if len(context.args) < 1:
        await update.message.reply_text("/removeadmin user_id")
        return
    
    delete_admin(int(context.args[0]))
    await update.message.reply_text("✅ Admin removed!")

# ========== LIST ADMINS ==========
async def listadmins(update, context):
    if not await check_admin(update, context):
        return
    
    admins = get_all_admins()
    if not admins:
        await update.message.reply_text("No admins found")
        return
    
    msg = "👑 ADMINS:\n\n"
    for a in admins:
        msg += f"• {a[2]} | Keyword: {a[3]} | `{a[1]}`\n"
    
    await update.message.reply_text(msg, parse_mode='Markdown')

# ========== BROADCAST (Owner Only) ==========
async def broadcast(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner!")
        return
    
    if len(context.args) < 1:
        await update.message.reply_text("/broadcast message")
        return
    
    msg = ' '.join(context.args)
    admins = get_all_admins()
    s = 0
    for a in admins:
        try:
            await context.bot.send_message(a[0], f"📢 {msg}")
            s += 1
        except:
            pass
    
    # Owner ko bhi bhejo
    await context.bot.send_message(OWNER_ID, f"📢 {msg}")
    
    await update.message.reply_text(f"✅ Sent to {s} admins")

# ========== STATS (Owner Only) ==========
async def stats(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner!")
        return
    
    total = conn.execute('SELECT COUNT(*) FROM payments').fetchone()[0]
    confirmed = conn.execute('SELECT COUNT(*) FROM payments WHERE status="confirmed"').fetchone()[0]
    cancelled = conn.execute('SELECT COUNT(*) FROM payments WHERE status="cancelled"').fetchone()[0]
    pending = conn.execute('SELECT COUNT(*) FROM payments WHERE status="pending"').fetchone()[0]
    amount = conn.execute('SELECT SUM(amount) FROM payments WHERE status="confirmed"').fetchone()[0] or 0
    
    await update.message.reply_text(f"""📊 PAYMENT STATISTICS

💰 Total Payments: {total}
✅ Confirmed: {confirmed}
❌ Cancelled: {cancelled}
⏳ Pending: {pending}
💵 Total Volume: ₹{amount:,.0f}""")

# ========== REGISTER ==========
app.add_handler(CommandHandler('start', start))
app.add_handler(CommandHandler('pay', pay))
app.add_handler(CommandHandler('confirm', confirm))
app.add_handler(CommandHandler('cancel', cancel))
app.add_handler(CommandHandler('delpay', delpay))
app.add_handler(CommandHandler('addadmin', addadmin))
app.add_handler(CommandHandler('removeadmin', removeadmin))
app.add_handler(CommandHandler('listadmins', listadmins))
app.add_handler(CommandHandler('broadcast', broadcast))
app.add_handler(CommandHandler('stats', stats))

# ========== FLASK ==========
flask_app = Flask(__name__)
@flask_app.route('/')
def home():
    return "Bot Running", 200

def run_flask():
    flask_app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 10000)))

threading.Thread(target=run_flask, daemon=True).start()

if __name__ == '__main__':
    print("🔥 TITAN ESCROW BOT STARTED!")
    print("✅ ONLY ADMINS CAN USE THIS BOT!")
    app.run_polling()