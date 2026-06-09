"""
Telegram 销售助手机器人
中文命令版 - 无需AI API
"""

import json, logging, os, asyncio, re
from datetime import datetime
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, MessageHandler, CommandHandler, CallbackQueryHandler, filters, ContextTypes
from telegram.error import TelegramError

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)
logger = logging.getLogger("SalesBot")

CONFIG_PATH   = "config.json"
PRODUCTS_PATH = "products.json"

def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

def load_products():
    if os.path.exists(PRODUCTS_PATH):
        with open(PRODUCTS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_products(products):
    with open(PRODUCTS_PATH, "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)

def extract_price_range(name):
    m = re.search(r'(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)', name)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r'(\d+(?:\.\d+)?)$', name)
    if m:
        v = float(m.group(1))
        return v, v
    return None

def extract_category(name):
    return re.sub(r'[\d\.\-]+$', '', name).strip()

def match_product(text):
    products = load_products()
    text_lower = text.lower()
    numbers = re.findall(r'\d+(?:\.\d+)?', text)
    query_price = float(numbers[0]) if numbers else None

    matched_category = None
    for key in products:
        cat = extract_category(key).lower()
        if cat and cat in text_lower:
            matched_category = extract_category(key)
            break

    if not matched_category:
        for key, slots in products.items():
            if key.lower() in text_lower:
                for i, slot in enumerate(slots):
                    if not slot.get("used"):
                        return key, i
        return None

    candidates = []
    for key in products:
        if extract_category(key) != matched_category:
            continue
        price_range = extract_price_range(key)
        if query_price is not None and price_range:
            lo, hi = price_range
            if lo <= query_price <= hi:
                candidates.append(key)
        elif query_price is None:
            candidates.append(key)

    if not candidates:
        candidates = [k for k in products if extract_category(k) == matched_category]

    for key in candidates:
        for i, slot in enumerate(products[key]):
            if not slot.get("used"):
                return key, i
    return None

def format_reply(name, price, details):
    details_text = "\n".join(f"• {d}" for d in details)
    return f"🛍 *{name}* — ¥{price}\n\n💳 *收款信息*\n{details_text}\n\n💬 付款后截图发给客服"

pending_replies = {}
bot_active = True  # 机器人工作状态

async def auto_delete_reply(app, chat_id, message_id, delay, key):
    await asyncio.sleep(delay)
    if key not in pending_replies:
        return
    try:
        await app.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass
    pending_replies.pop(key, None)

async def confirm_order(context, key, state):
    state["timer_task"].cancel()
    products = load_products()
    product_key = state["product_key"]
    slot_index = state["slot_index"]
    if product_key in products and slot_index < len(products[product_key]):
        products[product_key][slot_index]["used"] = True
        products[product_key][slot_index]["used_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        products[product_key][slot_index]["used_by"] = state["user_name"]
        save_products(products)
    cfg = load_config()
    price_match = re.search(r'\d+', product_key)
    display = f"进{price_match.group()}" if price_match else product_key
    try:
        await context.bot.send_message(chat_id=cfg["main_group_id"], text=display)
    except TelegramError as e:
        logger.error(f"主群通知失败: {e}")

async def cancel_order(context, chat_id, message_id, key):
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass
    pending_replies.pop(key, None)

def is_admin(user_id):
    return user_id in load_config().get("admin_ids", [])

# ═══════════════════════════════════════════════════════════════
#  管理员命令
# ═══════════════════════════════════════════════════════════════

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "🤖 *销售助手机器人*\n\n"
        "📋 *所有命令：*\n\n"
        "▶️ /开始 — 开始工作\n"
        "⏹ /停止 — 停止工作\n\n"
        "📦 *产品管理：*\n"
        "/查看 — 查看所有产品\n"
        "/重置 产品名 — 重置已使用\n"
        "/删除 产品名 — 删除产品\n"
        "/清理 — 清除所有产品\n\n"
        "⚙️ *设置：*\n"
        "/状态 — 查看运行状态\n"
        "/延时 秒数 — 设置自动删除时间\n\n"
        "📝 *主群添加产品：*\n"
        "`#手表5-8`\n`8000`\n`王军`\n`工商银行：xxx`\n`开户行：xxx`\n`身份证：xxx`\n`手机号：xxx`\n`备注：xxx`",
        parse_mode="Markdown",
    )

async def cmd_开始(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_active
    if not is_admin(update.effective_user.id):
        return
    bot_active = True
    await update.message.reply_text("▶️ 机器人已开始工作！")

async def cmd_停止(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_active
    if not is_admin(update.effective_user.id):
        return
    bot_active = False
    await update.message.reply_text("⏹ 机器人已停止工作")

async def cmd_查看(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    products = load_products()
    if not products:
        return await update.message.reply_text("📦 暂无产品\n\n在主群发 #产品名 格式添加")
    lines = ["📦 *产品列表：*\n"]
    for name, slots in products.items():
        available = sum(1 for s in slots if not s.get("used"))
        total = len(slots)
        lines.append(f"*{name}*（可用{available}/{total}）")
        for i, slot in enumerate(slots):
            status = "✅ 已使用" if slot.get("used") else "🟢 可用"
            used_info = f" — {slot['used_by']} {slot['used_at']}" if slot.get("used") else ""
            lines.append(f"  {i+1}. {status}{used_info}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

async def cmd_重置(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        return await update.message.reply_text("用法：/重置 产品名")
    name = " ".join(context.args)
    products = load_products()
    if name in products:
        for slot in products[name]:
            slot["used"] = False
            slot["used_at"] = None
            slot["used_by"] = None
        save_products(products)
        await update.message.reply_text(f"✅ 已重置：{name}（{len(products[name])}个全部可用）")
    else:
        await update.message.reply_text(f"❌ 未找到：{name}\n\n发 /查看 查看产品列表")

async def cmd_删除(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        return await update.message.reply_text("用法：/删除 产品名")
    name = " ".join(context.args)
    products = load_products()
    if name in products:
        del products[name]
        save_products(products)
        await update.message.reply_text(f"✅ 已删除：{name}")
    else:
        await update.message.reply_text(f"❌ 未找到：{name}")

async def cmd_清理(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    save_products({})
    await update.message.reply_text("✅ 所有产品已清除")

async def cmd_状态(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    cfg = load_config()
    products = load_products()
    total_slots = sum(len(s) for s in products.values())
    available_slots = sum(sum(1 for slot in s if not slot.get("used")) for s in products.values())
    status = "▶️ 工作中" if bot_active else "⏹ 已停止"
    await update.message.reply_text(
        f"📊 *机器人状态*\n\n"
        f"状态：{status}\n"
        f"主群：`{cfg.get('main_group_id')}`\n"
        f"销售群：{len(cfg.get('sales_group_ids', []))} 个\n"
        f"产品类别：{len(products)} 个\n"
        f"槽位：可用 {available_slots}/{total_slots}\n"
        f"自动删除：{cfg.get('auto_delete_seconds', 120)} 秒",
        parse_mode="Markdown",
    )

async def cmd_延时(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        return await update.message.reply_text("用法：/延时 秒数\n例如：/延时 180")
    try:
        seconds = int(context.args[0])
        assert 10 <= seconds <= 3600
    except:
        return await update.message.reply_text("❌ 请输入 10~3600 之间的数字")
    cfg = load_config()
    cfg["auto_delete_seconds"] = seconds
    save_config(cfg)
    await update.message.reply_text(f"✅ 自动删除时间已设为 {seconds} 秒")

# ═══════════════════════════════════════════════════════════════
#  消息处理
# ═══════════════════════════════════════════════════════════════

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return

    cfg = load_config()
    text = msg.text.strip()
    chat_id = msg.chat_id
    confirm_words = cfg.get("confirm_words", ["1", "好", "要", "确认", "ok", "OK", "是"])
    cancel_words  = cfg.get("cancel_words",  ["取消", "不要", "算了", "不用", "cancel"])

    # ── 主群：保存产品 ─────────────────────────────────────────
    if chat_id == cfg.get("main_group_id") and text.startswith("#"):
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        name = lines[0][1:].strip()
        if not name:
            return
        price   = lines[1] if len(lines) > 1 else ""
        details = lines[2:] if len(lines) > 2 else []
        products = load_products()
        if name not in products:
            products[name] = []
        products[name].append({
            "price": price, "details": details,
            "reply": format_reply(name, price, details),
            "used": False, "used_at": None, "used_by": None,
        })
        save_products(products)
        total = len(products[name])
        available = sum(1 for s in products[name] if not s.get("used"))
        await msg.reply_text(f"✅ 产品「{name}」已添加！共{total}个，可用{available}个")
        return

    # ── 机器人停止时不响应销售群 ───────────────────────────────
    if not bot_active:
        return

    # ── 销售群：确认/取消回复 ─────────────────────────────────
    if chat_id in cfg.get("sales_group_ids", []) and msg.reply_to_message:
        replied_id = msg.reply_to_message.message_id
        key = (chat_id, replied_id)
        if key in pending_replies:
            text_lower = text.lower()
            if any(w.lower() in text_lower for w in confirm_words) or text in confirm_words:
                state = pending_replies.pop(key)
                await confirm_order(context, key, state)
                try:
                    await msg.reply_to_message.edit_reply_markup(reply_markup=None)
                except:
                    pass
                return
            elif any(w in text for w in cancel_words):
                state = pending_replies.pop(key)
                state["timer_task"].cancel()
                await cancel_order(context, chat_id, replied_id, key)
                return

    # ── 销售群：匹配关键词 ────────────────────────────────────
    if chat_id in cfg.get("sales_group_ids", []):
        result = match_product(text)
        if not result:
            return
        product_key, slot_index = result
        products = load_products()
        slot = products[product_key][slot_index]
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ 已看到，谢谢", callback_data=f"ack:{chat_id}:{msg.message_id}:{product_key}:{slot_index}")
        ]])
        try:
            reply = await msg.reply_text(text=slot["reply"], parse_mode="Markdown", reply_markup=keyboard)
        except TelegramError as e:
            logger.error(f"回复失败: {e}")
            return
        key = (chat_id, reply.message_id)
        task = asyncio.create_task(
            auto_delete_reply(context.application, chat_id, reply.message_id,
                              cfg.get("auto_delete_seconds", 120), key)
        )
        pending_replies[key] = {
            "product_key": product_key,
            "slot_index": slot_index,
            "sales_group_name": msg.chat.title or str(chat_id),
            "user_name": msg.from_user.full_name,
            "user_mention": f"[{msg.from_user.full_name}](tg://user?id={msg.from_user.id})",
            "timer_task": task,
        }

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not query.data.startswith("ack:"):
        return
    parts = query.data.split(":", 4)
    chat_id = int(parts[1])
    product_key = parts[3]
    slot_index = int(parts[4])
    key = (chat_id, query.message.message_id)
    if key not in pending_replies:
        await query.edit_message_text("✅ 已记录")
        return
    state = pending_replies.pop(key)
    await confirm_order(context, key, state)
    await query.edit_message_text(f"✅ 已确认「{product_key}」")

def main():
    cfg = load_config()
    token = cfg.get("bot_token", "")
    if not token or token == "YOUR_BOT_TOKEN_HERE":
        print("⚠️  请填写 bot_token！")
        return
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start",  cmd_start))
    app.add_handler(CommandHandler("开始",   cmd_开始))
    app.add_handler(CommandHandler("停止",   cmd_停止))
    app.add_handler(CommandHandler("查看",   cmd_查看))
    app.add_handler(CommandHandler("重置",   cmd_重置))
    app.add_handler(CommandHandler("删除",   cmd_删除))
    app.add_handler(CommandHandler("清理",   cmd_清理))
    app.add_handler(CommandHandler("状态",   cmd_状态))
    app.add_handler(CommandHandler("延时",   cmd_延时))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(handle_callback))
    logger.info("🚀 销售助手机器人启动中...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
