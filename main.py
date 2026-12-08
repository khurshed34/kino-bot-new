import os
import json
import base64
import asyncio
import logging
import urllib.request
import urllib.error
import copy
import threading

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

# =========================================================
# CONFIG
# =========================================================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "6777943949"))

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

# Захираи база ба GitHub ҳар 10 дақиқа
BACKUP_INTERVAL = 600

# Ҳангоми фиристодани пост ба ҳар 10 истифодабаранда backup
BACKUP_EVERY = 10

REQUIRED_CHANNELS = [
    "@merlin267",
    REQUEST_CHANNEL,
    "@kinoj90",
]

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)

save_lock = asyncio.Lock()
github_backup_lock = threading.Lock()


# =========================================================
# DATABASE
# =========================================================

def default_db():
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
    if not os.path.exists(DB_FILE):
        return default_db()

    try:
        with open(DB_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return default_db()

        default = default_db()

        for key, value in default.items():
            if key not in data:
                data[key] = value

        if not isinstance(data["movies"], dict):
            data["movies"] = {}

        if not isinstance(data["users"], list):
            data["users"] = []

        if not isinstance(data["pending_requests"], dict):
            data["pending_requests"] = {}

        if not isinstance(data["request_users"], list):
            data["request_users"] = []

        if not isinstance(data["joined_at"], dict):
            data["joined_at"] = {}

        if not isinstance(data["last_active"], dict):
            data["last_active"] = {}

        if not isinstance(data["posts"], dict):
            data["posts"] = {}

        data["users"] = list(dict.fromkeys(data["users"]))
        data["request_users"] = list(
            dict.fromkeys(data["request_users"])
        )

        return data

    except Exception:
        logger.exception("Database loading failed")
        return default_db()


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


# =========================================================
# GITHUB BACKUP
# =========================================================

def github_backup(snapshot=None):
    if not GITHUB_TOKEN:
        logger.warning("GITHUB_TOKEN is missing")
        return False

    if snapshot is None:
        snapshot = copy.deepcopy(db)

    api_url = (
        f"https://api.github.com/repos/"
        f"{REPOSITORY}/contents/{DB_FILE}"
    )

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Kino-Bot",
    }

    content = json.dumps(
        snapshot,
        ensure_ascii=False,
        indent=2,
    )

    encoded_content = base64.b64encode(
        content.encode("utf-8")
    ).decode("utf-8")

    with github_backup_lock:

        for attempt in range(1, 4):
            try:
                sha = None

                # Гирифтани SHA-и файли база
                get_request = urllib.request.Request(
                    api_url + "?ref=" + BRANCH,
                    headers=headers,
                )

                try:
                    with urllib.request.urlopen(
                        get_request,
                        timeout=30,
                    ) as response:
                        result = json.loads(
                            response.read().decode("utf-8")
                        )
                        sha = result.get("sha")

                except urllib.error.HTTPError as error:
                    if error.code != 404:
                        raise

                payload = {
                    "message": "Update Kino Bot database",
                    "content": encoded_content,
                    "branch": BRANCH,
                }

                if sha:
                    payload["sha"] = sha

                request = urllib.request.Request(
                    api_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="PUT",
                )

                with urllib.request.urlopen(
                    request,
                    timeout=45,
                ) as response:
                    if response.status in (200, 201):
                        logger.info(
                            "GitHub database backup successful"
                        )
                        return True

            except Exception as error:
                logger.warning(
                    "GitHub backup attempt %s failed: %s",
                    attempt,
                    error,
                )

                if attempt < 3:
                    import time
                    time.sleep(attempt * 3)

        logger.error("GitHub backup failed after 3 attempts")
        return False


async def save_database(backup=False):
    async with save_lock:
        try:
            save_local()

            if backup:
                snapshot = copy.deepcopy(db)

                success = await asyncio.to_thread(
                    github_backup,
                    snapshot,
                )

                if not success:
                    logger.error(
                        "Local database saved, GitHub backup failed"
                    )

        except Exception:
            logger.exception("Database saving failed")


async def periodic_backup():
    while True:
        await asyncio.sleep(BACKUP_INTERVAL)
        await save_database(backup=True)


# =========================================================
# USERS
# =========================================================

def add_user(user_id):
    user_id = int(user_id)
    now = datetime.now(DUSHANBE_TZ).isoformat()

    if user_id not in db["users"]:
        db["users"].append(user_id)
        db["joined_at"][str(user_id)] = now

    db["last_active"][str(user_id)] = now


def is_admin(user_id):
    return int(user_id) == ADMIN_ID


# =========================================================
# KEYBOARDS
# =========================================================

def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Иловаи кино",
                callback_data="movie_add"
            ),
            InlineKeyboardButton(
                "🗑 Нест кардани кино",
                callback_data="movie_delete"
            ),
        ],
        [
            InlineKeyboardButton(
                "📢 Иловаи пост",
                callback_data="post_add"
            ),
            InlineKeyboardButton(
                "🗑 Нест кардани пост",
                callback_data="post_delete"
            ),
        ],
        [
            InlineKeyboardButton(
                "📊 Статистика",
                callback_data="stats"
            ),
        ],
    ])


def subscription_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📢 Merlin",
                url="https://t.me/merlin267"
            ),
        ],
        [
            InlineKeyboardButton(
                "📢 Канали заявка",
                url=REQUEST_LINK
            ),
        ],
        [
            InlineKeyboardButton(
                "📢 Dunyo Kino",
                url="https://t.me/kinoj90"
            ),
        ],
        [
            InlineKeyboardButton(
                "✅ Ман обуна шудам",
                callback_data="check"
            ),
        ],
    ])


# =========================================================
# SUBSCRIPTION CHECK
# =========================================================

async def check_subscriptions(bot, user_id):
    missing = []
    errors = []

    pending = db["pending_requests"].get(
        str(user_id), {}
    )

    for channel in REQUIRED_CHANNELS:

        if (
            channel == REQUEST_CHANNEL
            and pending.get("status") == "pending"
        ):
            continue

        try:
            member = await bot.get_chat_member(
                chat_id=channel,
                user_id=user_id,
            )

            status = member.status

            if status in (
                "member",
                "administrator",
                "creator",
            ):
                continue

            if status == "restricted" and member.is_member:
                continue

            missing.append(channel)

        except Exception as error:
            logger.warning(
                "Subscription check failed for %s: %s",
                channel,
                error,
            )
            errors.append(channel)

    return missing, errors


async def show_subscription_status(message):
    await message.reply_text(
        "⛔ Барои тамошои кино аввал ба каналҳои зерин обуна шавед.\n\n"
        "Пас аз обуна шудан тугмаи «Ман обуна шудам»-ро пахш кунед.",
        reply_markup=subscription_keyboard(),
    )


# =========================================================
# JOIN REQUEST
# =========================================================

async def join_request_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    request = update.chat_join_request

    if not request:
        return

    if request.chat.id != REQUEST_CHANNEL:
        return

    user_id = request.from_user.id
    now = datetime.now(DUSHANBE_TZ).isoformat()

    if user_id not in db["request_users"]:
        db["request_users"].append(user_id)

    db["pending_requests"][str(user_id)] = {
        "chat_id": request.chat.id,
        "date": now,
        "status": "pending",
    }

    await save_database(backup=True)

    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "📥 Дархости нави обуна\n\n"
                f"👤 ID: {user_id}\n"
                f"Ном: {request.from_user.full_name}"
            ),
        )
    except Exception:
        logger.exception("Admin notification failed")


# =========================================================
# MOVIES
# =========================================================

async def send_movie(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    code: str,
):
    movie = db["movies"].get(str(code))

    if not movie:
        await update.effective_message.reply_text(
            "❌ Ин кино ёфт нашуд."
        )
        return

    try:
        await context.bot.send_video(
            chat_id=update.effective_chat.id,
            video=movie["file_id"],
            caption=(
                f"🎬 {movie.get('title', 'Кино')}\n\n"
                f"{movie.get('description', '')}"
            ),
        )

        db["requests"] += 1
        await save_database()

    except Exception:
        logger.exception("Movie sending failed")
        await update.effective_message.reply_text(
            "❌ Ҳангоми фиристодани кино хато рӯй дод."
        )


# =========================================================
# START
# =========================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return

    add_user(user.id)
    await save_database()

    if is_admin(user.id) and not context.args:
        await message.reply_text(
            "👨‍💻 Панели идоракунии Kino Bot",
            reply_markup=admin_keyboard(),
        )
        return

    if not context.args:
        await message.reply_text(
            "🎬 Хуш омадед ба Kino Bot!\n\n"
            "Барои тамошои кино аз пайванди кино истифода баред."
        )
        return

    code = context.args[0]
    context.user_data["movie_code"] = code

    missing, errors = await check_subscriptions(
        context.bot,
        user.id,
    )

    if errors:
        await message.reply_text(
            "⚠️ Ҳоло обунаи шуморо санҷида натавонистам. "
            "Каме баъдтар боз кӯшиш кунед."
        )
        return

    if missing:
        await show_subscription_status(message)
        return

    await send_movie(update, context, code)


# =========================================================
# SUBSCRIPTION BUTTON
# =========================================================

async def check_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    code = context.user_data.get("movie_code")

    if not code:
        await query.message.reply_text(
            "❌ Пайванди кино аз нав кушода нашудааст."
        )
        return

    missing, errors = await check_subscriptions(
        context.bot,
        query.from_user.id,
    )

    if errors:
        await query.message.reply_text(
            "⚠️ Санҷиши обуна муваққатан дастрас нест. "
            "Баъдтар кӯшиш кунед."
        )
        return

    if missing:
        await query.message.reply_text(
            "❌ Шумо ҳанӯз ба ҳамаи каналҳои зарурӣ обуна нашудаед.",
            reply_markup=subscription_keyboard(),
        )
        return

    await send_movie(
        update,
        context,
        code,
    )


# =========================================================
# STATISTICS
# =========================================================

def get_stats():
    now = datetime.now(DUSHANBE_TZ)
    today = now.date()

    new_today = 0
    active_today = 0

    for value in db["joined_at"].values():
        try:
            if datetime.fromisoformat(value).date() == today:
                new_today += 1
        except Exception:
            pass

    for value in db["last_active"].values():
        try:
            if datetime.fromisoformat(value).date() == today:
                active_today += 1
        except Exception:
            pass

    return (
        "📊 Статистикаи Kino Bot\n\n"
        f"👥 Истифодабарандагон: {len(db['users'])}\n"
        f"🆕 Истифодабарандагони нав имрӯз: {new_today}\n"
        f"🟢 Фаъол имрӯз: {active_today}\n"
        f"🎬 Шумораи киноҳо: {len(db['movies'])}\n"
        f"📢 Постҳо: {len(db['posts'])}\n"
        f"▶️ Дархости кино: {db['requests']}\n"
        f"📥 Дархостҳои канал: {len(db['request_users'])}"
    )


# =========================================================
# POSTS
# =========================================================

def next_post_id():
    post_id = int(db.get("next_post_id", 1))
    db["next_post_id"] = post_id + 1
    return str(post_id)


async def send_one_post(bot, user_id, post):
    post_type = post.get("type")
    file_id = post.get("file_id")
    text = post.get("text", "")

    if post_type == "photo":
        message = await bot.send_photo(
            chat_id=user_id,
            photo=file_id,
            caption=text or None,
        )

    elif post_type == "video":
        message = await bot.send_video(
            chat_id=user_id,
            video=file_id,
            caption=text or None,
        )

    else:
        message = await bot.send_message(
            chat_id=user_id,
            text=text,
        )

    return message.message_id


async def broadcast_post_to_users(
    bot,
    post_id,
):
    post = db["posts"].get(str(post_id))

    if not post:
        return 0, 0

    users = list(db["users"])

    post.setdefault("sent_messages", [])
    post.setdefault("sent_user_ids", [])

    post["status"] = "publishing"

    await save_database(backup=True)

    sent = len(post["sent_user_ids"])
    failed = 0
    batch_count = 0

    already_sent = set(post["sent_user_ids"])

    for user_id in users:

        if user_id in already_sent:
            continue

        try:
            message_id = await send_one_post(
                bot,
                user_id,
                post,
            )

            post["sent_messages"].append({
                "user_id": user_id,
                "message_id": message_id,
            })

            post["sent_user_ids"].append(user_id)

            sent += 1
            batch_count += 1

            # Ҳар 10 фиристодан база ба GitHub меравад
            backup_now = batch_count >= BACKUP_EVERY

            await save_database(backup=backup_now)

            if backup_now:
                batch_count = 0

            await asyncio.sleep(0.05)

        except Exception as error:
            failed += 1
            logger.warning(
                "Post sending failed for %s: %s",
                user_id,
                error,
            )

    post["status"] = "published"
    post["sent"] = sent
    post["failed"] = failed

    await save_database(backup=True)

    return sent, failed


async def save_post_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    post_type,
    file_id=None,
    text="",
):
    post_id = next_post_id()

    db["posts"][post_id] = {
        "type": post_type,
        "file_id": file_id,
        "text": text,
        "sent_messages": [],
        "sent_user_ids": [],
        "status": "created",
        "created_at": datetime.now(
            DUSHANBE_TZ
        ).isoformat(),
    }

    await save_database(backup=True)

    await update.effective_message.reply_text(
        f"📢 Пост #{post_id} қабул шуд.\n"
        "Фиристодан ба истифодабарандагон оғоз мешавад."
    )

    sent, failed = await broadcast_post_to_users(
        context.bot,
        post_id,
    )

    await update.effective_message.reply_text(
        "✅ Фиристодани пост анҷом ёфт.\n\n"
        f"📨 Фиристода шуд: {sent}\n"
        f"❌ Хато: {failed}"
    )

    context.user_data.clear()


async def delete_post_by_id(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    post_id,
):
    post = db["posts"].get(str(post_id))

    if not post:
        await update.effective_message.reply_text(
            "❌ Пост ёфт нашуд."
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

        except Exception:
            failed += 1

    del db["posts"][str(post_id)]

    await save_database(backup=True)

    await update.effective_message.reply_text(
        "🗑 Нест кардани пост анҷом ёфт.\n\n"
        f"✅ Нест шуд: {deleted}\n"
        f"⚠️ Нест нашуд: {failed}"
    )

    context.user_data.clear()


# =========================================================
# ADMIN CALLBACKS
# =========================================================

async def admin_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        return

    data = query.data

    if data == "movie_add":
        context.user_data["state"] = "full_video"

        await query.message.reply_text(
            "🎬 Видеои пурраи киноро фиристед."
        )

    elif data == "movie_delete":
        context.user_data["state"] = "delete_movie"

        await query.message.reply_text(
            "🗑 Рақами киноеро, ки нест кардан мехоҳед, фиристед."
        )

    elif data == "post_add":
        context.user_data["state"] = "post_content"

        await query.message.reply_text(
            "📢 Матн, акс ё видеои постро фиристед.\n\n"
            "Ин пост ба ҳамаи истифодабарандагони бот меравад."
        )

    elif data == "post_delete":
        context.user_data["state"] = "delete_post"

        await query.message.reply_text(
            "Рақами постро барои нест кардан фиристед."
        )

    elif data == "stats":
        await query.message.reply_text(
            get_stats()
        )


# =========================================================
# ADMIN VIDEO
# =========================================================

async def admin_video(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")
    video = update.message.video

    if state == "full_video":

        try:
            forwarded = await context.bot.forward_message(
                chat_id=STORAGE_CHANNEL,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
            )

            if forwarded.video:
                file_id = forwarded.video.file_id
            else:
                file_id = video.file_id

        except Exception:
            logger.exception("Video forwarding failed")
            file_id = video.file_id

        context.user_data["pending_file_id"] = file_id
        context.user_data["state"] = "title"

        await update.message.reply_text(
            "✅ Видео қабул шуд.\n\n"
            "Акнун номи киноро фиристед."
        )

    elif state == "preview":

        context.user_data["preview_type"] = "video"
        context.user_data["preview_file_id"] = video.file_id

        await publish_movie(update, context)

    elif state == "post_content":

        await save_post_content(
            update,
            context,
            "video",
            file_id=video.file_id,
            text=video.caption or "",
        )


# =========================================================
# ADMIN PHOTO
# =========================================================

async def admin_photo(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")
    photo = update.message.photo[-1]

    if state == "preview":

        context.user_data["preview_type"] = "photo"
        context.user_data["preview_file_id"] = photo.file_id

        await publish_movie(update, context)

    elif state == "post_content":

        await save_post_content(
            update,
            context,
            "photo",
            file_id=photo.file_id,
            text=update.message.caption or "",
        )


# =========================================================
# ADMIN TEXT
# =========================================================

async def admin_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    state = context.user_data.get("state")
    text = update.message.text.strip()

    if state == "title":

        context.user_data["pending_title"] = text
        context.user_data["state"] = "description"

        await update.message.reply_text(
            "📝 Тавсифи киноро фиристед.\n"
            "Агар тавсиф лозим набошад, нуқта (.) фиристед."
        )

    elif state == "description":

        context.user_data["pending_description"] = (
            "" if text == "." else text
        )

        context.user_data["state"] = "preview"

        await update.message.reply_text(
            "🖼 Акнун акси муқова ё видеои кӯтоҳи пешнамоишро фиристед.\n\n"
            "Агар пешнамоиш лозим набошад, /publish нависед."
        )

    elif state == "delete_movie":

        code = text

        if code not in db["movies"]:
            await update.message.reply_text(
                "❌ Ин рақами кино вуҷуд надорад."
            )
            return

        movie = db["movies"][code]

        try:
            message_id = movie.get("channel_message_id")

            if message_id:
                await context.bot.delete_message(
                    chat_id=MAIN_CHANNEL,
                    message_id=message_id,
                )

        except Exception:
            logger.exception("Movie channel message deletion failed")

        del db["movies"][code]

        await save_database(backup=True)

        context.user_data.clear()

        await update.message.reply_text(
            f"✅ Кинои #{code} нест карда шуд."
        )

    elif state == "delete_post":

        await delete_post_by_id(
            update,
            context,
            text,
        )

    elif state == "post_content":

        await save_post_content(
            update,
            context,
            "text",
            text=text,
        )


# =========================================================
# PUBLISH MOVIE
# =========================================================

async def publish_movie(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    file_id = context.user_data.get("pending_file_id")
    title = context.user_data.get("pending_title")
    description = context.user_data.get(
        "pending_description",
        "",
    )

    if not file_id or not title:
        await update.effective_message.reply_text(
            "❌ Маълумоти кино пурра нест."
        )
        return

    numbers = []

    for key in db["movies"]:
        try:
            numbers.append(int(key))
        except Exception:
            pass

    code = str(max(numbers, default=100) + 1)

    bot_info = await context.bot.get_me()
    watch_link = f"https://t.me/{bot_info.username}?start={code}"

    caption = (
        f"🎬 {title}\n\n"
        f"{description}"
    ).strip()

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "▶️ ТАМОШОИ КИНО",
                url=watch_link,
            )
        ]
    ])

    preview_type = context.user_data.get("preview_type")
    preview_file_id = context.user_data.get(
        "preview_file_id"
    )

    try:
        if preview_type == "photo" and preview_file_id:
            posted = await context.bot.send_photo(
                chat_id=MAIN_CHANNEL,
                photo=preview_file_id,
                caption=caption,
                reply_markup=keyboard,
            )

        elif preview_type == "video" and preview_file_id:
            posted = await context.bot.send_video(
                chat_id=MAIN_CHANNEL,
                video=preview_file_id,
                caption=caption,
                reply_markup=keyboard,
            )

        else:
            posted = await context.bot.send_message(
                chat_id=MAIN_CHANNEL,
                text=caption,
                reply_markup=keyboard,
            )

    except Exception:
        logger.exception("Movie publishing failed")

        await update.effective_message.reply_text(
            "❌ Кино ба канал фиристода нашуд. "
            "Ҳуқуқи ботро дар канал санҷед."
        )
        return

    db["movies"][code] = {
        "file_id": file_id,
        "title": title,
        "description": description,
        "channel_message_id": posted.message_id,
        "created_at": datetime.now(
            DUSHANBE_TZ
        ).isoformat(),
    }

    await save_database(backup=True)

    context.user_data.clear()

    await update.effective_message.reply_text(
        "✅ Кино бомуваффақият илова шуд!\n\n"
        f"🎬 Ном: {title}\n"
        f"🔢 Рақам: {code}\n\n"
        f"🔗 Пайванд: {watch_link}",
    )


# =========================================================
# COMMANDS
# =========================================================

async def publish_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("state") != "preview":
        await update.message.reply_text(
            "❌ Аввал видеои кино, ном ва тавсифро ворид кунед."
        )
        return

    await publish_movie(update, context)


async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        "👨‍💻 Панели идоракунии Kino Bot",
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
        "❌ Амалиёт бекор карда шуд."
    )


# =========================================================
# STARTUP / SHUTDOWN
# =========================================================

async def post_init(application: Application):
    logger.info("Kino Bot starting...")

    logger.info(
        "Movies: %s | Users: %s | Requests: %s",
        len(db["movies"]),
        len(db["users"]),
        len(db["request_users"]),
    )

    # Захираи база ҳангоми оғоз
    await save_database(backup=True)

    # Backup-и автоматӣ
    application.bot_data["backup_task"] = asyncio.create_task(
        periodic_backup()
    )

    logger.info("Automatic database backup started")


async def post_shutdown(application: Application):
    logger.info("Kino Bot shutting down...")

    task = application.bot_data.get("backup_task")

    if task:
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

    # Захираи охирин ҳангоми қатъи муқаррарӣ
    await save_database(backup=True)

    logger.info("Final database backup finished")


# =========================================================
# MAIN
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add it to GitHub Secrets."
        )

    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # Commands
    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        CommandHandler("publish", publish_command)
    )

    application.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    # Join requests
    application.add_handler(
        ChatJoinRequestHandler(join_request_handler)
    )

    # Subscription button
    application.add_handler(
        CallbackQueryHandler(
            check_button,
            pattern="^check$",
        )
    )

    # Admin buttons
    application.add_handler(
        CallbackQueryHandler(
            admin_callback,
            pattern="^(movie_add|movie_delete|post_add|post_delete|stats)$",
        )
    )

    # Admin media and text
    application.add_handler(
        MessageHandler(
            filters.VIDEO,
            admin_video,
        )
    )

    application.add_handler(
        MessageHandler(
            filters.PHOTO,
            admin_photo,
        )
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            admin_text,
        )
    )

    logger.info("Kino Bot is running")

    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False,
    )


if __name__ == "__main__":
    main()
