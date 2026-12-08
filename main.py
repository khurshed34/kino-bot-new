
import os
import json
import base64
import asyncio
import logging
import urllib.request
import urllib.error

from datetime import datetime, timezone, timedelta

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ChatJoinRequestHandler,
    ContextTypes,
    filters,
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

DUSHANBE_TZ = timezone(timedelta(hours=5))

BACKUP_EVERY = 10

REQUIRED_CHANNELS = [
    {
        "id": "@merlin267",
        "name": "Merlin",
        "url": "https://t.me/merlin267",
    },
    {
        "id": REQUEST_CHANNEL,
        "name": "Канали заявка",
        "url": REQUEST_LINK,
    },
    {
        "id": MAIN_CHANNEL,
        "name": "Канали кино",
        "url": "https://t.me/kinoj90",
    },
]

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

save_lock = asyncio.Lock()


# =====================================================
# DATABASE
# =====================================================

def default_database():
    return {
        "movies": {},
        "users": [],
        "requests": 0,
        "pending_requests": {},
        "request_users": [],
        "joined_at": {},
        "last_active": {},
        "posts": {},
        "next_post_id": 1,
    }


def load_db():
    default = default_database()

    try:
        with open(DB_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return default

        for key, value in default.items():
            data.setdefault(key, value)

        for key in ("users", "request_users"):
            data[key] = list(set(
                int(x) for x in data.get(key, [])
            ))

        for key in (
            "movies",
            "pending_requests",
            "joined_at",
            "last_active",
            "posts",
        ):
            if not isinstance(data[key], dict):
                data[key] = {}

        return data

    except FileNotFoundError:
        return default

    except Exception:
        logging.exception("Database load error")
        return default


db = load_db()


def save_local():
    temporary_file = DB_FILE + ".tmp"

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            db,
            file,
            ensure_ascii=False,
            indent=2,
        )

    os.replace(temporary_file, DB_FILE)


def github_backup():
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN missing")
        return False

    api_url = (
        f"https://api.github.com/repos/{REPOSITORY}"
        f"/contents/{DB_FILE}?ref={BRANCH}"
    )

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    sha = None

    try:
        request = urllib.request.Request(
            api_url,
            headers=headers,
        )

        with urllib.request.urlopen(
            request,
            timeout=30,
        ) as response:
            sha = json.loads(
                response.read()
            ).get("sha")

    except urllib.error.HTTPError as error:
        if error.code != 404:
            logging.error("GitHub read error: %s", error)
            return False

    except Exception:
        logging.exception("GitHub read failed")
        return False

    content = json.dumps(
        db,
        ensure_ascii=False,
        indent=2,
    )

    payload = {
        "message": "Update Kino Bot database",
        "content": base64.b64encode(
            content.encode("utf-8")
        ).decode("utf-8"),
        "branch": BRANCH,
    }

    if sha:
        payload["sha"] = sha

    request = urllib.request.Request(
        api_url.split("?")[0],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="PUT",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=30,
        ) as response:
            logging.info(
                "GitHub backup OK: %s",
                response.status,
            )
            return True

    except Exception:
        logging.exception("GitHub backup failed")
        return False


async def save_database(backup=True):
    async with save_lock:
        try:
            save_local()

            if backup:
                await asyncio.to_thread(github_backup)

        except Exception:
            logging.exception("Database save failed")


def add_user(user_id):
    user_id = int(user_id)
    now = datetime.now(DUSHANBE_TZ).isoformat()

    if user_id not in db["users"]:
        db["users"].append(user_id)
        db["joined_at"][str(user_id)] = now

    db["last_active"][str(user_id)] = now


# =====================================================
# KEYBOARDS
# =====================================================

def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Иловаи кино",
                callback_data="movie_add",
            )
        ],
        [
            InlineKeyboardButton(
                "🗑 Нест кардани кино",
                callback_data="movie_delete",
            )
        ],
        [
            InlineKeyboardButton(
                "📢 Пост гузоштан",
                callback_data="post_add",
            )
        ],
        [
            InlineKeyboardButton(
                "🗑 Нест кардани пост",
                callback_data="post_delete",
            )
        ],
        [
            InlineKeyboardButton(
                "📊 Омори бот",
                callback_data="stats",
            )
        ],
    ])


def subscription_keyboard(missing):
    buttons = []

    for channel in missing:
        buttons.append([
            InlineKeyboardButton(
                "➕ Обуна: " + channel["name"],
                url=channel["url"],
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "🔄 Санҷиши обуна",
            callback_data="check",
        )
    ])

    return InlineKeyboardMarkup(buttons)


def is_admin(user_id):
    return int(user_id) == ADMIN_ID


# =====================================================
# SUBSCRIPTION
# =====================================================

async def check_subscription(user_id, context):
    missing = []
    errors = []

    user_key = str(user_id)

    for channel in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(
                chat_id=channel["id"],
                user_id=user_id,
            )

            status = member.status

            subscribed = status in (
                "member",
                "administrator",
                "creator",
            )

            if status == "restricted":
                subscribed = bool(
                    getattr(member, "is_member", False)
                )

            if not subscribed:
                if (
                    channel["id"] == REQUEST_CHANNEL
                    and user_key in db["pending_requests"]
                ):
                    continue

                missing.append(channel)

        except Exception as error:
            if (
                channel["id"] == REQUEST_CHANNEL
                and user_key in db["pending_requests"]
            ):
                continue

            logging.error(
                "SUB CHECK ERROR | %s | %s",
                channel["id"],
                error,
            )

            errors.append({
                "channel": channel,
                "error": str(error),
            })

    return missing, errors


async def show_subscription_status(
    message,
    missing,
    errors,
):
    text = (
        "🎬 Барои гирифтани кино ба каналҳои "
        "зерин обуна шавед:\n\n"
    )

    for channel in missing:
        text += "❌ " + channel["name"] + "\n"

    if errors:
        text += (
            "\n⚠️ Каналҳоро санҷида натавонистам. "
            "Иҷозатҳои ботро санҷед."
        )
    else:
        text += (
            "\nПас аз обуна шудан "
            "«Санҷиши обуна»-ро пахш кунед."
        )

    await message.reply_text(
        text,
        reply_markup=subscription_keyboard(missing),
    )


# =====================================================
# JOIN REQUEST
# =====================================================

async def join_request_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    join_request = update.chat_join_request

    if (
        not join_request
        or join_request.chat.id != REQUEST_CHANNEL
    ):
        return

    user_id = int(join_request.from_user.id)
    user_key = str(user_id)

    if user_id not in db["request_users"]:
        db["request_users"].append(user_id)

    db["pending_requests"][user_key] = {
        "chat_id": join_request.chat.id,
        "date": join_request.date.isoformat(),
        "status": "pending",
    }

    await save_database()

    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "📩 Дархости нави обуна!\n\n"
                f"👤 User ID: {user_id}\n"
                f"📊 Дархосткунандагон: "
                f"{len(db['request_users'])}"
            ),
        )

    except Exception:
        logging.exception("Admin notification failed")


# =====================================================
# MOVIES
# =====================================================

async def send_movie(chat_id, context, code):
    movie = db["movies"].get(str(code))

    if not movie:
        await context.bot.send_message(
            chat_id,
            "❌ Ин кино дар база нест!",
        )
        return

    await context.bot.send_video(
        chat_id=chat_id,
        video=movie["file_id"],
        caption=movie.get("title", "🎬 Кино"),
    )

    db["requests"] += 1
    await save_database()


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    user_id = user.id

    add_user(user_id)
    await save_database()

    if is_admin(user_id) and not context.args:
        await update.message.reply_text(
            "👑 Панели админ",
            reply_markup=admin_keyboard(),
        )
        return

    if not context.args:
        await update.message.reply_text(
            "🎬 Хуш омадед!\n\n"
            "Барои гирифтани кино тугмаи "
            "«Тамошо»-ро аз канали мо пахш кунед."
        )
        return

    code = context.args[0]
    context.user_data["movie_code"] = code

    missing, errors = await check_subscription(
        user_id,
        context,
    )

    if errors or missing:
        await show_subscription_status(
            update.message,
            missing,
            errors,
        )
        return

    await send_movie(
        update.effective_chat.id,
        context,
        code,
    )


async def check_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    code = context.user_data.get("movie_code")

    if not code:
        await query.message.reply_text(
            "❌ Рамзи кино ёфт нашуд. "
            "Аз нав тугмаи «Тамошо»-ро пахш кунед."
        )
        return

    missing, errors = await check_subscription(
        user_id,
        context,
    )

    if errors or missing:
        await show_subscription_status(
            query.message,
            missing,
            errors,
        )
        return

    await send_movie(
        query.message.chat_id,
        context,
        code,
    )


# =====================================================
# STATS
# =====================================================

def calculate_stats():
    today = datetime.now(DUSHANBE_TZ).date()

    users = set(db["users"])
    request_users = set(db["request_users"])

    new_today = 0
    active_today = 0

    for user_id in users:
        joined = db["joined_at"].get(str(user_id))
        active = db["last_active"].get(str(user_id))

        try:
            if (
                joined
                and datetime.fromisoformat(joined).date() == today
            ):
                new_today += 1

            if (
                active
                and datetime.fromisoformat(active).date() == today
            ):
                active_today += 1

        except Exception:
            pass

    return {
        "users": len(users),
        "request_users": len(request_users),
        "total": len(users | request_users),
        "new_today": new_today,
        "active_today": active_today,
        "movies": len(db["movies"]),
        "posts": len(db["posts"]),
        "requests": db["requests"],
    }


# =====================================================
# POST MANAGEMENT
# =====================================================

def next_post_id():
    post_id = int(db.get("next_post_id", 1))
    db["next_post_id"] = post_id + 1
    return str(post_id)


async def send_one_post(context, user_id, post):
    post_type = post.get("type")

    if post_type == "photo":
        return await context.bot.send_photo(
            chat_id=user_id,
            photo=post["file_id"],
            caption=post.get("caption", ""),
        )

    if post_type == "video":
        return await context.bot.send_video(
            chat_id=user_id,
            video=post["file_id"],
            caption=post.get("caption", ""),
        )

    return await context.bot.send_message(
        chat_id=user_id,
        text=post.get("text", ""),
    )


async def broadcast_post_to_users(context, post):
    user_ids = list(dict.fromkeys(
        int(uid) for uid in db.get("users", [])
    ))

    post.setdefault("sent_messages", [])
    post.setdefault("sent_user_ids", [])

    sent_ids = set(
        int(uid) for uid in post["sent_user_ids"]
    )

    success = len(sent_ids)
    failed = 0
    new_sent = 0

    post["status"] = "publishing"
    await save_database()

    for user_id in user_ids:
        if user_id in sent_ids:
            continue

        try:
            sent = await send_one_post(
                context,
                user_id,
                post,
            )

            post["sent_messages"].append({
                "user_id": user_id,
                "message_id": sent.message_id,
            })

            post["sent_user_ids"].append(user_id)

            sent_ids.add(user_id)
            success += 1
            new_sent += 1

            save_local()

            if new_sent >= BACKUP_EVERY:
                await asyncio.to_thread(github_backup)
                new_sent = 0

            await asyncio.sleep(0.05)

        except Exception as error:
            failed += 1

            logging.warning(
                "Broadcast failed | USER=%s | %s",
                user_id,
                error,
            )

    post["sent_count"] = success
    post["failed_count"] = failed
    post["status"] = "published"
    post["published_at"] = (
        datetime.now(DUSHANBE_TZ).isoformat()
    )

    await save_database()

    logging.info(
        "POST FINISHED | SENT=%s | FAILED=%s",
        success,
        failed,
    )

    return success, failed


async def save_post_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.message
    post = {}

    if message.photo:
        post = {
            "type": "photo",
            "file_id": message.photo[-1].file_id,
            "caption": message.caption or "",
        }

    elif message.video:
        post = {
            "type": "video",
            "file_id": message.video.file_id,
            "caption": message.caption or "",
        }

    elif message.text:
        post = {
            "type": "text",
            "text": message.text,
        }

    else:
        await message.reply_text(
            "❌ Танҳо матн, сурат ё видео фиристед."
        )
        return

    post_id = next_post_id()

    post["created_at"] = (
        datetime.now(DUSHANBE_TZ).isoformat()
    )

    post["status"] = "publishing"
    db["posts"][post_id] = post

    await save_database()

    try:
        success, failed = await broadcast_post_to_users(
            context,
            db["posts"][post_id],
        )

        await message.reply_text(
            "✅ Паҳнкунии пост анҷом ёфт!\n\n"
            f"👥 Расид: {success}\n"
            f"⚠️ Нарасид: {failed}\n"
            f"🆔 Рамз: {post_id}",
            reply_markup=admin_keyboard(),
        )

    except Exception:
        logging.exception("Post publish error")

        await message.reply_text(
            "⚠️ Паҳнкунӣ қатъ шуд. "
            "Хатогиро аз Actions санҷед."
        )

    context.user_data.clear()


async def delete_post_by_id(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    post_id: str,
):
    post = db["posts"].get(str(post_id))

    if not post:
        await update.effective_message.reply_text(
            "❌ Ин рамзи пост ёфт нашуд."
        )
        return

    deleted = 0
    failed = 0

    for item in post.get("sent_messages", []):
        try:
            await context.bot.delete_message(
                chat_id=item["user_id"],
                message_id=item["message_id"],
            )
            deleted += 1

        except Exception as error:
            failed += 1
            logging.warning(
                "Delete failed: %s",
                error,
            )

    del db["posts"][str(post_id)]

    await save_database()

    await update.effective_message.reply_text(
        f"✅ Пост {post_id} нест карда шуд.\n\n"
        f"🗑 Покшуда: {deleted}\n"
        f"⚠️ Пок нашуда: {failed}",
        reply_markup=admin_keyboard(),
    )


# =====================================================
# ADMIN CALLBACKS
# =====================================================

async def admin_buttons(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        return

    action = query.data

    if action == "movie_add":
        context.user_data.clear()
        context.user_data["state"] = "full_video"

        await query.message.reply_text(
            "📹 Видеои пурраи киноро фиристед."
        )

    elif action == "movie_delete":
        context.user_data.clear()
        context.user_data["state"] = "delete_movie"

        await query.message.reply_text(
            "Рамзи киноеро фиристед, ки нест кардан мехоҳед."
        )

    elif action == "post_add":
        context.user_data.clear()
        context.user_data["state"] = "post_content"

        await query.message.reply_text(
            "📢 Матн, сурат ё видеои постро фиристед.\n\n"
            "Пост ба истифодабарандагони бот фиристода мешавад."
        )

    elif action == "post_delete":
        context.user_data.clear()
        context.user_data["state"] = "delete_post"

        await query.message.reply_text(
            "🗑 Рамзи постро фиристед."
        )

    elif action == "stats":
        stats = calculate_stats()

        text = (
            "📊 ОМОРИ БОТ\n\n"
            f"👥 Ҳамагӣ: {stats['total']}\n"
            f"🤖 Оғозкардагони бот: {stats['users']}\n"
            f"📩 Дархосткунандагони канал: {stats['request_users']}\n\n"
            f"🆕 Нав имрӯз: {stats['new_today']}\n"
            f"🟢 Фаъол имрӯз: {stats['active_today']}\n\n"
            f"🎬 Киноҳо: {stats['movies']}\n"
            f"📢 Постҳо: {stats['posts']}\n"
            f"🔎 Дархостҳои кино: {stats['requests']}"
        )

        await query.message.reply_text(
            text,
            reply_markup=admin_keyboard(),
        )


# =====================================================
# ADMIN MEDIA HANDLERS
# =====================================================

async def admin_video(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")

    if state == "full_video":
        try:
            forwarded = await context.bot.forward_message(
                chat_id=STORAGE_CHANNEL,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
            )

            if not forwarded.video:
                await update.message.reply_text(
                    "❌ Видеоро ҳамчун видео фиристед."
                )
                return

            context.user_data["pending_file_id"] = (
                forwarded.video.file_id
            )

            context.user_data["state"] = "title"

            await update.message.reply_text(
                "✅ Видео нигоҳ дошта шуд.\n"
                "Акнун номи киноро нависед."
            )

        except Exception:
            logging.exception("Storage forward failed")

            await update.message.reply_text(
                "❌ Видео ба канали нигоҳдорӣ фиристода нашуд. "
                "Иҷозатҳои администраторро санҷед."
            )

    elif state == "preview":
        context.user_data["preview"] = {
            "type": "video",
            "file_id": update.message.video.file_id,
        }

        await publish_movie(update, context)

    elif state == "post_content":
        await save_post_content(update, context)


async def admin_photo(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")

    if state == "preview":
        context.user_data["preview"] = {
            "type": "photo",
            "file_id": update.message.photo[-1].file_id,
        }

        await publish_movie(update, context)

    elif state == "post_content":
        await save_post_content(update, context)


# =====================================================
# ADMIN TEXT HANDLER
# =====================================================

async def admin_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")
    value = (update.message.text or "").strip()

    if state == "post_content":
        await save_post_content(update, context)
        return

    if state == "delete_post":
        await delete_post_by_id(
            update,
            context,
            value,
        )
        context.user_data.clear()
        return

    if state == "title":
        if not value:
            await update.message.reply_text(
                "❌ Номи кино холӣ буда наметавонад."
            )
            return

        context.user_data["title"] = value
        context.user_data["state"] = "description"

        await update.message.reply_text(
            "📝 Маълумоти кӯтоҳ дар бораи кино нависед."
        )
        return

    if state == "description":
        if not value:
            await update.message.reply_text(
                "❌ Маълумот холӣ буда наметавонад."
            )
            return

        context.user_data["description"] = value
        context.user_data["state"] = "preview"

        await update.message.reply_text(
            "🖼 Сурат ё трейлери кӯтоҳ фиристед.\n"
            "Агар пешнамоиш лозим набошад, /publish нависед."
        )
        return

    if state == "delete_movie":
        code = value
        movie = db["movies"].get(code)

        if not movie:
            await update.message.reply_text(
                "❌ Ин рамзи кино ёфт нашуд."
            )
        else:
            channel_message_id = movie.get(
                "channel_message_id"
            )

            if channel_message_id:
                try:
                    await context.bot.delete_message(
                        chat_id=MAIN_CHANNEL,
                        message_id=channel_message_id,
                    )
                except Exception:
                    logging.exception(
                        "Could not delete channel post"
                    )

            del db["movies"][code]
            await save_database()

            await update.message.reply_text(
                f"✅ Кинои {code} нест карда шуд.",
                reply_markup=admin_keyboard(),
            )

        context.user_data.clear()


# =====================================================
# PUBLISH MOVIE
# =====================================================

async def publish_movie(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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
        int(x) for x in db["movies"]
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
            url=watch_url,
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
            sent = await context.bot.send_photo(
                chat_id=MAIN_CHANNEL,
                photo=preview["file_id"],
                caption=caption,
                reply_markup=keyboard,
            )

        elif preview and preview["type"] == "video":
            sent = await context.bot.send_video(
                chat_id=MAIN_CHANNEL,
                video=preview["file_id"],
                caption=caption,
                reply_markup=keyboard,
            )

        else:
            sent = await context.bot.send_message(
                chat_id=MAIN_CHANNEL,
                text=caption,
                reply_markup=keyboard,
            )

        db["movies"][code] = {
            "file_id": file_id,
            "title": title,
            "description": description,
            "channel_message_id": sent.message_id,
        }

        await save_database()

        await update.effective_message.reply_text(
            f"✅ Кино нашр шуд!\n"
            f"🎬 {title}\n"
            f"🔢 Рамз: {code}",
            reply_markup=admin_keyboard(),
        )

    except Exception:
        logging.exception("Movie publish failed")

        await update.effective_message.reply_text(
            "❌ Нашри кино иҷро нашуд. "
            "Иҷозатҳои администраторро санҷед."
        )

    context.user_data.clear()


# =====================================================
# COMMANDS
# =====================================================

async def publish_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("state") != "preview":
        return

    await publish_movie(update, context)


async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "👑 Панели админ",
        reply_markup=admin_keyboard(),
    )


async def cancel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Амалиёт бекор карда шуд.",
        reply_markup=admin_keyboard(),
    )


# =====================================================
# STARTUP
# =====================================================

async def post_init(app: Application):
    logging.info("==============================")
    logging.info("KINO BOT STARTED")
    logging.info("Movies: %s", len(db["movies"]))
    logging.info("Users: %s", len(db["users"]))
    logging.info("Requests: %s", len(db["pending_requests"]))
    logging.info("Posts: %s", len(db["posts"]))
    logging.info("Scheduled posts: DISABLED")
    logging.info("Instagram: DISABLED")
    logging.info("==============================")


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

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("admin", admin_command)
    )

    app.add_handler(
        CommandHandler("publish", publish_command)
    )

    app.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    app.add_handler(
        ChatJoinRequestHandler(join_request_handler)
    )

    app.add_handler(
        CallbackQueryHandler(
            check_button,
            pattern="^check$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            admin_buttons,
            pattern=(
                "^(movie_add|movie_delete|post_add|"
                "post_delete|stats)$"
            ),
        )
    )

    app.add_handler(
        MessageHandler(
            filters.VIDEO,
            admin_video,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.PHOTO,
            admin_photo,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            admin_text,
        )
    )

    logging.info("POLLING STARTING")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()
