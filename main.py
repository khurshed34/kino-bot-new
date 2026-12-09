import os
import json
import base64
import asyncio
import logging
import urllib.request
import urllib.error

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ChatJoinRequestHandler,
    ContextTypes,
    filters
)

# =====================================================
# CONFIG
# =====================================================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 6777943949

MAIN_CHANNEL = "@kinoj90"
STORAGE_CHANNEL = "@kusyi8"

REQUEST_CHANNEL = -1004307552065
REQUEST_LINK = "https://t.me/+lb1ZPri4VWs3ZTUy"

DB_FILE = "movies.json"

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
REPOSITORY = os.getenv(
    "GITHUB_REPOSITORY",
    "khurshed34/kino-bot-new"
)
BRANCH = os.getenv("GITHUB_REF_NAME", "main")

BACKUP_EVERY = 10

REQUIRED_CHANNELS = [
    {
        "id": "@merlin267",
        "url": "https://t.me/merlin267"
    },
    {
        "id": REQUEST_CHANNEL,
        "url": REQUEST_LINK
    },
    {
        "id": "@kinoj90",
        "url": "https://t.me/kinoj90"
    }
]

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)

logger = logging.getLogger("KINO_BOT")


# =====================================================
# DATABASE
# =====================================================

def load_db():
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            data.setdefault("movies", {})
            data.setdefault("users", [])
            data.setdefault("requests", 0)
            data.setdefault("pending_requests", {})
            data.setdefault("request_users", [])
            data.setdefault("posts", {})
            data.setdefault("next_post_id", 1)

            return data

    except Exception as error:
        logger.warning("Database load error: %s", error)

    return {
        "movies": {},
        "users": [],
        "requests": 0,
        "pending_requests": {},
        "request_users": [],
        "posts": {},
        "next_post_id": 1
    }


db = load_db()


def save_local():
    temporary = DB_FILE + ".tmp"

    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(
            db,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temporary, DB_FILE)


def github_backup():
    if not GITHUB_TOKEN:
        logger.warning("GITHUB_TOKEN ёфт нашуд.")
        return

    url = (
        f"https://api.github.com/repos/{REPOSITORY}"
        f"/contents/{DB_FILE}?ref={BRANCH}"
    )

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    sha = None

    try:
        req = urllib.request.Request(
            url,
            headers=headers
        )

        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read())
            sha = result.get("sha")

    except urllib.error.HTTPError as error:
        if error.code != 404:
            logger.error("GitHub read error: %s", error)
            return

    content = json.dumps(
        db,
        ensure_ascii=False,
        indent=2
    )

    payload = {
        "message": "Save Kino Bot database",
        "content": base64.b64encode(
            content.encode("utf-8")
        ).decode("utf-8"),
        "branch": BRANCH
    }

    if sha:
        payload["sha"] = sha

    req = urllib.request.Request(
        url.split("?")[0],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="PUT"
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            logger.info("GitHub backup OK: %s", response.status)

    except Exception as error:
        logger.error("GitHub backup failed: %s", error)


async def save_database():
    save_local()
    await asyncio.to_thread(github_backup)


# =====================================================
# ADMIN
# =====================================================

def is_admin(user_id):
    return user_id == ADMIN_ID


def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Иловаи кино",
                callback_data="add"
            )
        ],
        [
            InlineKeyboardButton(
                "🗑 Нест кардани кино",
                callback_data="delete"
            )
        ],
        [
            InlineKeyboardButton(
                "📢 Иловаи пост",
                callback_data="post_add"
            )
        ],
        [
            InlineKeyboardButton(
                "🗑 Нест кардани пост",
                callback_data="post_delete"
            )
        ],
        [
            InlineKeyboardButton(
                "📊 Омори бот",
                callback_data="stats"
            )
        ]
    ])


# =====================================================
# SUBSCRIPTION
# =====================================================

async def check_subscription(user_id, context):
    missing = []

    for channel in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(
                channel["id"],
                user_id
            )

            if member.status in (
                "member",
                "administrator",
                "creator"
            ):
                continue

            if (
                member.status == "restricted"
                and member.is_member
            ):
                continue

            missing.append(channel)

        except Exception as error:
            logger.warning(
                "Subscription check error: %s",
                error
            )
            missing.append(channel)

    return missing


def sub_keyboard(missing):
    buttons = []

    for channel in missing:
        buttons.append([
            InlineKeyboardButton(
                "➕ Обуна шудан",
                url=channel["url"]
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "✅ Санҷиши обуна",
            callback_data="check"
        )
    ])

    return InlineKeyboardMarkup(buttons)


# =====================================================
# JOIN REQUESTS
# =====================================================

async def join_request_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    request = update.chat_join_request

    if not request:
        return

    if request.chat.id != REQUEST_CHANNEL:
        return

    user_id = request.from_user.id

    if user_id not in db["request_users"]:
        db["request_users"].append(user_id)

    db["pending_requests"][str(user_id)] = {
        "status": "pending",
        "chat_id": request.chat.id,
        "date": str(request.date)
    }

    await save_database()

    try:
        await context.bot.send_message(
            ADMIN_ID,
            "📥 Дархости нави ҳамроҳшавӣ!\n\n"
            f"👤 Ном: {request.from_user.full_name}\n"
            f"🆔 ID: {user_id}"
        )

    except Exception as error:
        logger.warning(
            "Admin notification error: %s",
            error
        )


# =====================================================
# MOVIES
# =====================================================

async def send_movie(chat_id, context, code):
    movie = db["movies"].get(str(code))

    if not movie:
        await context.bot.send_message(
            chat_id,
            "❌ Ин кино дар база нест!"
        )
        return

    try:
        await context.bot.send_video(
            chat_id=chat_id,
            video=movie["file_id"],
            caption=movie.get("title", "🎬 Кино")
        )

        db["requests"] += 1
        await save_database()

    except Exception as error:
        logger.error("Movie sending error: %s", error)

        await context.bot.send_message(
            chat_id,
            "❌ Ҳангоми фиристодани кино хато шуд."
        )


# =====================================================
# START
# =====================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id

    if user_id not in db["users"]:
        db["users"].append(user_id)
        await save_database()

    if is_admin(user_id) and not context.args:
        await update.message.reply_text(
            "👑 Панели админ",
            reply_markup=admin_keyboard()
        )
        return

    if not context.args:
        await update.message.reply_text(
            "🎬 Хуш омадед!\n"
            "Барои гирифтани кино тугмаи Тамошоро "
            "аз канали мо пахш кунед."
        )
        return

    code = context.args[0]
    context.user_data["movie_code"] = code

    missing = await check_subscription(
        user_id,
        context
    )

    if missing:
        await update.message.reply_text(
            "❗ Барои гирифтани кино ба ҳамаи каналҳо обуна шавед:",
            reply_markup=sub_keyboard(missing)
        )
        return

    await send_movie(
        update.effective_chat.id,
        context,
        code
    )


async def check_button(update, context):
    query = update.callback_query
    await query.answer()

    code = context.user_data.get("movie_code")

    if not code:
        await query.message.reply_text(
            "Рамзи кино ёфт нашуд."
        )
        return

    missing = await check_subscription(
        query.from_user.id,
        context
    )

    if missing:
        await query.message.reply_text(
            "❗ Ҳоло ба ҳамаи каналҳо обуна нестед:",
            reply_markup=sub_keyboard(missing)
        )
        return

    await send_movie(
        query.message.chat_id,
        context,
        code
    )


# =====================================================
# POSTS
# =====================================================

def create_post_id():
    post_id = int(db.get("next_post_id", 1))
    db["next_post_id"] = post_id + 1
    return str(post_id)


async def send_post_to_user(bot, user_id, post):
    post_type = post["type"]

    if post_type == "photo":
        message = await bot.send_photo(
            chat_id=user_id,
            photo=post["file_id"],
            caption=post.get("text") or None
        )

    elif post_type == "video":
        message = await bot.send_video(
            chat_id=user_id,
            video=post["file_id"],
            caption=post.get("text") or None
        )

    else:
        message = await bot.send_message(
            chat_id=user_id,
            text=post["text"]
        )

    return message.message_id


async def broadcast_post(bot, post_id):
    post = db["posts"].get(str(post_id))

    if not post:
        return 0, 0

    users = list(db["users"])

    post.setdefault("sent_messages", [])
    post.setdefault("sent_user_ids", [])

    already_sent = set(post["sent_user_ids"])

    sent = len(already_sent)
    failed = 0
    batch = 0

    post["status"] = "publishing"
    await save_database()

    for user_id in users:
        if user_id in already_sent:
            continue

        try:
            message_id = await send_post_to_user(
                bot,
                user_id,
                post
            )

            post["sent_messages"].append({
                "user_id": user_id,
                "message_id": message_id
            })

            post["sent_user_ids"].append(user_id)

            sent += 1
            batch += 1

            save_local()

            if batch >= BACKUP_EVERY:
                await save_database()
                batch = 0

            await asyncio.sleep(0.05)

        except Exception as error:
            failed += 1

            logger.warning(
                "Post sending error for %s: %s",
                user_id,
                error
            )

    post["status"] = "published"
    post["sent"] = sent
    post["failed"] = failed

    await save_database()

    return sent, failed


async def create_post(
    update,
    context,
    post_type,
    file_id=None,
    text=""
):
    post_id = create_post_id()

    db["posts"][post_id] = {
        "type": post_type,
        "file_id": file_id,
        "text": text,
        "sent_messages": [],
        "sent_user_ids": [],
        "status": "created"
    }

    await save_database()

    await update.effective_message.reply_text(
        f"📢 Пост #{post_id} қабул шуд.\n"
        "Фиристодан оғоз шуд..."
    )

    sent, failed = await broadcast_post(
        context.bot,
        post_id
    )

    await update.effective_message.reply_text(
        "✅ Фиристодани пост анҷом ёфт!\n\n"
        f"📨 Фиристода шуд: {sent}\n"
        f"❌ Хато: {failed}"
    )

    context.user_data.clear()


async def delete_post(update, context, post_id):
    post = db["posts"].get(str(post_id))

    if not post:
        await update.effective_message.reply_text(
            "❌ Ин пост ёфт нашуд."
        )
        return

    deleted = 0
    failed = 0

    for item in post.get("sent_messages", []):
        try:
            await context.bot.delete_message(
                chat_id=item["user_id"],
                message_id=item["message_id"]
            )

            deleted += 1

        except Exception as error:
            failed += 1
            logger.warning(
                "Delete post error: %s",
                error
            )

    del db["posts"][str(post_id)]

    await save_database()

    context.user_data.clear()

    await update.effective_message.reply_text(
        "🗑 Нест кардани пост анҷом ёфт!\n\n"
        f"✅ Нест шуд: {deleted}\n"
        f"❌ Хато: {failed}"
    )


# =====================================================
# ADMIN BUTTONS
# =====================================================

async def admin_buttons(update, context):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        return

    if query.data == "add":
        context.user_data["state"] = "full_video"

        await query.message.reply_text(
            "📹 Видеои пурраи киноро ба ман фиристед."
        )

    elif query.data == "delete":
        context.user_data["state"] = "delete"

        await query.message.reply_text(
            "Рамзи киноеро, ки нест кардан мехоҳед, фиристед."
        )

    elif query.data == "post_add":
        context.user_data["state"] = "post_content"

        await query.message.reply_text(
            "📢 Матн, акс ё видеои постро фиристед.\n\n"
            "Пост ба ҳамаи истифодабарандагони бот фиристода мешавад."
        )

    elif query.data == "post_delete":
        context.user_data["state"] = "post_delete"

        if not db["posts"]:
            await query.message.reply_text(
                "❌ Ҳоло пост мавҷуд нест."
            )
            return

        post_list = "\n".join(
            f"📢 Пост #{post_id} — {post.get('status', 'unknown')}"
            for post_id, post in db["posts"].items()
        )

        await query.message.reply_text(
            "Рақами постро барои нест кардан фиристед:\n\n"
            + post_list
        )

    elif query.data == "stats":
        await query.message.reply_text(
            "📊 ОМОРИ БОТ\n\n"
            f"👥 Истифодабарандагон: {len(db['users'])}\n"
            f"🎬 Киноҳо: {len(db['movies'])}\n"
            f"🔎 Дархостҳо: {db['requests']}\n"
            f"📥 Дархостҳои канал: {len(db['request_users'])}\n"
            f"📢 Постҳо: {len(db['posts'])}"
        )


# =====================================================
# ADMIN VIDEO
# =====================================================

async def admin_video(update, context):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")

    if state == "post_content":
        await create_post(
            update,
            context,
            "video",
            file_id=update.message.video.file_id,
            text=update.message.caption or ""
        )
        return

    if state == "full_video":
        try:
            forwarded = await context.bot.forward_message(
                chat_id=STORAGE_CHANNEL,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id
            )

            video = forwarded.video

            if not video:
                await update.message.reply_text(
                    "❌ Видеоро ҳамчун видео фиристед."
                )
                return

            context.user_data["pending_file_id"] = video.file_id
            context.user_data["state"] = "title"

            await update.message.reply_text(
                "✅ Видео дар канали нигоҳдорӣ сабт шуд.\n"
                "Акнун номи киноро нависед."
            )

        except Exception as error:
            logger.error("Storage error: %r", error)

            await update.message.reply_text(
                f"❌ Хатои фиристодани видео:\n{error}"
            )

    elif state == "preview":
        context.user_data["preview"] = {
            "type": "video",
            "file_id": update.message.video.file_id
        }

        await publish_movie(update, context)


# =====================================================
# ADMIN PHOTO
# =====================================================

async def admin_photo(update, context):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")

    if state == "post_content":
        await create_post(
            update,
            context,
            "photo",
            file_id=update.message.photo[-1].file_id,
            text=update.message.caption or ""
        )
        return

    if state != "preview":
        return

    context.user_data["preview"] = {
        "type": "photo",
        "file_id": update.message.photo[-1].file_id
    }

    await publish_movie(update, context)


# =====================================================
# ADMIN TEXT
# =====================================================

async def admin_text(update, context):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")
    value = update.message.text.strip()

    if state == "post_content":
        await create_post(
            update,
            context,
            "text",
            text=value
        )

    elif state == "post_delete":
        await delete_post(
            update,
            context,
            value
        )

    elif state == "title":
        context.user_data["title"] = value
        context.user_data["state"] = "description"

        await update.message.reply_text(
            "📝 Маълумоти кӯтоҳ дар бораи кино нависед."
        )

    elif state == "description":
        context.user_data["description"] = value
        context.user_data["state"] = "preview"

        await update.message.reply_text(
            "🖼 Акнун сурат ё трейлери кӯтоҳ фиристед.\n"
            "Агар пешнамоиш лозим набошад, /publish нависед."
        )

    elif state == "delete":
        code = value

        if code in db["movies"]:
            del db["movies"][code]
            await save_database()

            await update.message.reply_text(
                f"✅ Кинои {code} нест карда шуд."
            )

        else:
            await update.message.reply_text(
                "❌ Ин рамз ёфт нашуд."
            )

        context.user_data.clear()


# =====================================================
# PUBLISH MOVIE
# =====================================================

async def publish_movie(update, context):
    user_data = context.user_data

    file_id = user_data.get("pending_file_id")
    title = user_data.get("title")
    description = user_data.get("description")

    if not file_id or not title or not description:
        await update.effective_message.reply_text(
            "❌ Маълумот пурра нест."
        )
        return

    numbers = [
        int(x)
        for x in db["movies"]
        if str(x).isdigit()
    ]

    code = str(max(numbers, default=100) + 1)

    bot_info = await context.bot.get_me()
    watch_url = (
        f"https://t.me/{bot_info.username}?start={code}"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "🎬 Тамошо",
            url=watch_url
        )
    ]])

    caption = (
        f"🎬 {title}\n\n"
        f"{description}\n\n"
        f"🔢 Рамзи кино: {code}"
    )

    preview = user_data.get("preview")

    try:
        if preview and preview["type"] == "photo":
            await context.bot.send_photo(
                MAIN_CHANNEL,
                photo=preview["file_id"],
                caption=caption,
                reply_markup=keyboard
            )

        elif preview and preview["type"] == "video":
            await context.bot.send_video(
                MAIN_CHANNEL,
                video=preview["file_id"],
                caption=caption,
                reply_markup=keyboard
            )

        else:
            await context.bot.send_message(
                MAIN_CHANNEL,
                text=caption,
                reply_markup=keyboard
            )

        db["movies"][code] = {
            "file_id": file_id,
            "title": title,
            "description": description
        }

        await save_database()

        await update.effective_message.reply_text(
            f"✅ Кино нашр шуд!\n"
            f"🎬 {title}\n"
            f"🔢 Рамз: {code}",
            reply_markup=admin_keyboard()
        )

    except Exception as error:
        logger.error("Publish error: %s", error)

        await update.effective_message.reply_text(
            f"❌ Нашри кино иҷро нашуд:\n{error}"
        )

    context.user_data.clear()


# =====================================================
# COMMANDS
# =====================================================

async def publish_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("state") != "preview":
        return

    await publish_movie(update, context)


async def admin_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "👑 Панели админ",
        reply_markup=admin_keyboard()
    )


async def cancel_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Амалиёт бекор карда шуд."
    )


# =====================================================
# STARTUP
# =====================================================

async def post_init(app):
    logger.info("KINO BOT STARTED")
    logger.info("Movies loaded: %s", len(db["movies"]))
    logger.info("Users loaded: %s", len(db["users"]))
    logger.info("Posts loaded: %s", len(db["posts"]))
    logger.info("Join requests: %s", len(db["request_users"]))


# =====================================================
# MAIN
# =====================================================

def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN ёфт нашуд!")

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("publish", publish_command))
    app.add_handler(CommandHandler("cancel", cancel_command))

    app.add_handler(
        ChatJoinRequestHandler(join_request_handler)
    )

    app.add_handler(
        CallbackQueryHandler(
            check_button,
            pattern="^check$"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            admin_buttons,
            pattern="^(add|delete|stats|post_add|post_delete)$"
        )
    )

    app.add_handler(
        MessageHandler(filters.VIDEO, admin_video)
    )

    app.add_handler(
        MessageHandler(filters.PHOTO, admin_photo)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            admin_text
        )
    )

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
