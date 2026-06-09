"""
Telegram 销售助手机器人 - AI驱动版
- 自然语言指令控制所有功能
- 智能价格区间匹配
- 多槽位排队系统
- 多种确认/取消方式
"""

import json, logging, os, asyncio, re
from datetime import datetime
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, MessageHandler, CommandHandler, CallbackQueryHandler, filters, ContextTypes
from telegram.error import TelegramError
import urllib.request

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)
logger = logging.getLogger("SalesBot")

CONFIG_PATH   = "config.json"
PRODUCTS_PATH = "products.json"

# ─── 配置 ──────────────────────────────────────────────────────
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

# ─── AI 指令处理 ───────────────────────────────────────────────
async def ask_claude(user_message: str, system: str) -> str:
    """调用 Claude API 理解用户指令"""
    import urllib.request, json as _json
    payload = _json.dumps({
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 1000,
        "system": system,
        "messages": [{"role": "user", "content": user_message}]
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload,
        headers={"Content-Type": "application/json", "anthropic-version": "2023-06-01"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = _json.loads(resp.read())
            return data["content"][0]["text"]
    except Exception as e:
        logger.error(f"Claude API 错误: {e}")
        return None

async def process_admin_command(text: str, update: Update, context: ContextTypes.DEFAULT_TYPE):
    """用AI理解管理员的自然语言指令并执行"""
    cfg = load_config()
    products = load_products()

    system = f"""你是一个Telegram销售机器人的管理助手。根据管理员的指令，返回JSON格式的操作指令。

当前配置：
- 主群ID: {cfg.get('main_group_id')}
- 销售群: {cfg.get('sales_group_ids')}
- 自动删除时间: {cfg.get('auto_delete_seconds')}秒
- 确认词: {cfg.get('confirm_words', ['1','好','要','确认','ok','OK'])}
- 取消词: {cfg.get('cancel_words', ['取消','不要','算了','不用'])}
- 当前产品: {list(products.keys())}

你只能返回以下JSON格式之一，不要返回其他内容：

1. 添加产品：
{{"action":"add_product","name":"手表5-8","price":"8000","details":["王军","工商银行：xxx","开户行：xxx","身份证：xxx","手机号：xxx","备注：xxx"]}}

2. 删除产品：
{{"action":"del_product","name":"手表5-8"}}

3. 重置产品：
{{"action":"reset_product","name":"手表5-8"}}

4. 查看产品：
{{"action":"list_products"}}

5. 修改设置：
{{"action":"update_config","key":"auto_delete_seconds","value":180}}
{{"action":"update_config","key":"confirm_words","value":["1","好","要","确认"]}}
{{"action":"update_config","key":"cancel_words","value":["取消","不要","算了"]}}

6. 添加销售群：
{{"action":"add_sales_group","group_id":-1001234567890}}

7. 查看状态：
{{"action":"status"}}

8. 无法理解：
{{"action":"unknown","message":"我不理解这个指令，请换个方式说"}}

只返回JSON，不要任何解释。"""

    response = await ask_claude(text, system)
    if not response:
        await update.message.reply_text("❌ AI服务暂时不可用，请稍后再试")
        return

    try:
        # 清理响应
        response = response.strip()
        if "```" in response:
            response = re.sub(r'```json?\n?', '', response).replace('```', '').strip()
        cmd = json.loads(response)
    except:
        await update.message.reply_text(f"❌ 无法解析指令，请换个方式说")
        return

    action = cmd.get("action")

    # ── 执行指令 ─────────────────────────────────────────────
    if action == "add_product":
        name = cmd["name"]
        price = cmd.get("price", "")
        details = cmd.get("details", [])
        if name not in products:
            products[name] = []
        reply_text = format_reply(name, price, details)
        products[name].append({
            "price": price, "details": details, "reply": reply_text,
            "used": False, "used_at": None, "used_by": None,
        })
        save_products(products)
        total = len(products[name])
        available = sum(1 for s in products[name] if not s.get("used"))
        await update.message.reply_text(f"✅ 产品「{name}」已添加！\n共 {total} 个，可用 {available} 个")

    elif action == "del_product":
        name = cmd["name"]
        if name in products:
            del products[name]
            save_products(products)
            await update.message.reply_text(f"✅ 已删除产品：{name}")
        else:
            await update.message.reply_text(f"❌ 未找到产品：{name}\n当前产品：{', '.join(products.keys())}")

    elif action == "reset_product":
        name = cmd["name"]
        if name in products:
            for slot in products[name]:
                slot["used"] = False
                slot["used_at"] = None
                slot["used_by"] = None
            save_products(products)
            await update.message.reply_text(f"✅ 已重置：{name}（{len(products[name])}个全部可用）")
        else:
            await update.message.reply_text(f"❌ 未找到：{name}")

    elif action == "list_products":
        if not products:
            await update.message.reply_text("📦 暂无产品\n\n直接告诉我要添加什么产品即可")
            return
        lines = ["📦 产品列表：\n"]
        for name, slots in products.items():
            available = sum(1 for s in slots if not s.get("used"))
            total = len(slots)
            lines.append(f"*{name}*（可用{available}/{total}）")
            for i, slot in enumerate(slots):
                status = "✅ 已使用" if slot.get("used") else "🟢 可用"
                used_info = f" — {slot['used_by']} {slot['used_at']}" if slot.get("used") else ""
                lines.append(f"  {i+1}. {status}{used_info}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    elif action == "update_config":
        key = cmd["key"]
        value = cmd["value"]
        cfg[key] = value
        save_config(cfg)
        key_names = {
            "auto_delete_seconds": "自动删除时间",
            "confirm_words": "确认词",
            "cancel_words": "取消词",
        }
        await update.message.reply_text(f"✅ 已更新{key_names.get(key, key)}：{value}")

    elif action == "add_sales_group":
        group_id = cmd["group_id"]
        if group_id not in cfg.get("sales_group_ids", []):
            cfg.setdefault("sales_group_ids", []).append(group_id)
            save_config(cfg)
            await update.message.reply_text(f"✅ 已添加销售群：{group_id}")
        else:
            await update.message.reply_text("ℹ️ 该群已存在")

    elif action == "status":
        total_slots = sum(len(s) for s in products.values())
        available_slots = sum(sum(1 for slot in s if not slot.get("used")) for s in products.values())
        await update.message.reply_text(
            f"📊 机器人状态\n\n"
            f"主群：{cfg.get('main_group_id')}\n"
            f"销售群：{cfg.get('sales_group_ids')}\n"
            f"产品类别：{len(products)} 个\n"
            f"槽位：可用 {available_slots}/{total_slots}\n"
            f"自动删除：{cfg.get('auto_delete_seconds', 120)} 秒\n"
            f"确认词：{cfg.get('confirm_words', ['1','好','要','确认','ok'])}\n"
            f"取消词：{cfg.get('cancel_words', ['取消','不要','算了'])}"
        )

    else:
        await update.message.reply_text(cmd.get("message", "❌ 我不理解这个指令，请换个方式说"))

# ─── 智能匹配 ──────────────────────────────────────────────────
def extract_price_range(name: str):
    m = re.search(r'(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)', name)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r'(\d+(?:\.\d+)?)$', name)
    if m:
        v = float(m.group(1))
        return v, v
    return None

def extract_category(name: str):
    return re.sub(r'[\d\.\-]+$', '', name).strip()

def match_product(text: str):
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

# ─── 待回复追踪 ────────────────────────────────────────────────
pending_replies = {}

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
    """确认订单，标记已用，通知主群"""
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
    # 主群只显示简单信息
    price_match = re.search(r'\d+', product_key)
    display = f"进{price_match.group()}" if price_match else product_key
    try:
        await context.bot.send_message(chat_id=cfg["main_group_id"], text=display)
    except TelegramError as e:
        logger.error(f"主群通知失败: {e}")

async def cancel_order(context, chat_id, message_id, key):
    """取消订单，删除消息"""
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass
    pending_replies.pop(key, None)

# ─── 消息处理 ──────────────────────────────────────────────────
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return

    cfg = load_config()
    text = msg.text.strip()
    chat_id = msg.chat_id
    confirm_words = cfg.get("confirm_words", ["1", "好", "要", "确认", "ok", "OK", "👍"])
    cancel_words  = cfg.get("cancel_words",  ["取消", "不要", "算了", "不用", "cancel"])

    logger.info(f"✉️ chat_id={chat_id} text={text[:50]}")

    # ── 管理员私聊 → AI处理指令 ───────────────────────────────
    if msg.chat.type == "private" and msg.from_user.id in cfg.get("admin_ids", []):
        await process_admin_command(text, update, context)
        return

    # ── 主群：保存产品（#格式）────────────────────────────────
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

    # ── 销售群：检查确认/取消回复 ─────────────────────────────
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

# ─── 按钮回调 ──────────────────────────────────────────────────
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
    await query.edit_message_text(f"✅ 已确认「{product_key}」", parse_mode="Markdown")

# ─── 点赞回应 ──────────────────────────────────────────────────
async def handle_reaction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reaction = update.message_reaction
    if not reaction:
        return
    chat_id = reaction.chat.id
    msg_id = reaction.message_id
    key = (chat_id, msg_id)
    if key not in pending_replies:
        return
    new_reactions = [r.emoji for r in reaction.new_reaction if hasattr(r, "emoji")]
    if any(e in ["👍", "❤️", "🔥", "✅"] for e in new_reactions):
        state = pending_replies.pop(key)
        await confirm_order(context, key, state)

# ─── 启动命令 ──────────────────────────────────────────────────
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cfg = load_config()
    if update.effective_user.id in cfg.get("admin_ids", []):
        await update.message.reply_text(
            "🤖 *销售助手机器人已启动*\n\n"
            "直接告诉我要做什么，例如：\n\n"
            "• `帮我添加手表5-8，收款人王军，工商银行6215580200000421166，开户行北京公益桥支行，身份证140225197109040032，手机19510308553`\n"
            "• `查看所有产品`\n"
            "• `重置手表5-8`\n"
            "• `删除手表10-15`\n"
            "• `把自动删除时间改成3分钟`\n"
            "• `查看状态`\n\n"
            "主群添加产品也可以发：\n"
            "`#手表5-8`\n`8000`\n`王军`\n`工商银行：xxx`\n`...`",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text("🤖 销售助手机器人运行中")

def main():
    cfg = load_config()
    token = cfg.get("bot_token", "")
    if not token or token == "YOUR_BOT_TOKEN_HERE":
        print("⚠️  请填写 bot_token！")
        return
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(handle_callback))
    logger.info("🚀 销售助手机器人启动中...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
