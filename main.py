
import os
import json
import base64
import asyncio
import logging
import urllib.request
import urllib.error

from datetime import datetime, timezone, timedelta

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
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
ADMIN_ID = 6777943949

MAIN_CHANNEL = "@kinoj90"
STORAGE_CHANNEL = "@kusyi8"
REQUEST_CHANNEL = -1004307552065

REQUEST_LINK = "https://t.me/+lb1ZPri4VWs3ZTUy"
INSTAGRAM_URL = "https://www.instagram.com/dunyo.kino90/"

DB_FILE = "movies.json"

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
REPOSITORY = os.getenv(
    "GITHUB_REPOSITORY",
    "khurshed34/kino-bot-new"
)
BRANCH = os.getenv("GITHUB_REF_NAME", "main")

DUSHANBE_TZ = timezone(timedelta(hours=5))

SCHEDULER_INTERVAL = 15
BACKUP_EVERY = 5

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
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)

save_lock = asyncio.Lock()
active_posts = set()


# =========================================================
# DATABASE
# =========================================================

def default_database():
    return {
        "movies": {},
        "users": [],
        "requests": 0,
        "pending_requests": {},
        "request_users": [],
        "instagram_confirmed": [],
        "joined_at": {},
        "last_active": {},
        "posts": {},
        "next_post_id": 1,
    }


def github_api_url():
    return (
        f"https://api.github.com/repos/{REPOSITORY}"
        f"/contents/{DB_FILE}"
    )


def github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def github_restore():
    """
    Агар movies.json дар компютери Actions набошад,
    база аз GitHub барқарор карда мешавад.
    """

    if not GITHUB_TOKEN:
        return False

    url = f"{github_api_url()}?ref={BRANCH}"

    try:
        request = urllib.request.Request(
            url,
            headers=github_headers(),
        )

        with urllib.request.urlopen(
            request,
            timeout=30,
        ) as response:
            result = json.loads(response.read())

        encoded = result.get("content", "")
        content = base64.b64decode(encoded).decode("utf-8")

        data = json.loads(content)

        if not isinstance(data, dict):
            return False

        temporary = DB_FILE + ".restore"

        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2,
            )

        os.replace(temporary, DB_FILE)

        logging.info("DATABASE RESTORED FROM GITHUB")
        return True

    except urllib.error.HTTPError as error:
        if error.code == 404:
            logging.info("GitHub database not found yet")
        else:
            logging.exception("GitHub restore HTTP error")

    except Exception:
        logging.exception("GitHub restore failed")

    return False


def normalize_database(data):
    default = default_database()

    if not isinstance(data, dict):
        return default

    for key, value in default.items():
        if key not in data:
            data[key] = value

    for key in (
        "users",
        "request_users",
        "instagram_confirmed",
    ):
        try:
            data[key] = list(set(
                int(x) for x in (data.get(key) or [])
            ))
        except Exception:
            data[key] = []

    for key in (
        "movies",
        "pending_requests",
        "joined_at",
        "last_active",
        "posts",
    ):
        if not isinstance(data.get(key), dict):
            data[key] = {}

    try:
        data["requests"] = int(data.get("requests", 0))
    except Exception:
        data["requests"] = 0

    try:
        data["next_post_id"] = int(
            data.get("next_post_id", 1)
        )
    except Exception:
        data["next_post_id"] = 1

    return data


def load_db():
    if not os.path.exists(DB_FILE):
        github_restore()

    try:
        with open(DB_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        logging.info("DATABASE LOADED")
        return normalize_database(data)

    except FileNotFoundError:
        logging.info("NEW DATABASE CREATED")
        return default_database()

    except Exception:
        logging.exception("Database load error")
        return default_database()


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


def github_backup(content):
    """
    Нусхаи база ба GitHub фиристода мешавад.
    """

    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN missing")
        return False

    api_url = (
        f"{github_api_url()}?ref={BRANCH}"
    )

    headers = github_headers()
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
            existing = json.loads(response.read())

        sha = existing.get("sha")

        try:
            old_content = base64.b64decode(
                existing.get("content", "")
            ).decode("utf-8")

            if old_content == content:
                logging.info("GitHub database already up to date")
                return True

        except Exception:
            pass

    except urllib.error.HTTPError as error:
        if error.code != 404:
            logging.error(
                "GitHub read error: %s",
                error,
            )
            return False

    except Exception:
        logging.exception("GitHub read failed")
        return False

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
        github_api_url(),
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
                "GITHUB BACKUP SUCCESS | %s",
                response.status,
            )
            return True

    except Exception:
        logging.exception("GitHub backup failed")
        return False


async def save_database(backup=True):
    """
    Сабти база дар файл ва дар ҳолати зарурӣ GitHub.
    """

    async with save_lock:
        try:
            save_local()

            if backup:
                content = json.dumps(
                    db,
                    ensure_ascii=False,
                    indent=2,
                )

                await asyncio.to_thread(
                    github_backup,
                    content,
                )

        except Exception:
            logging.exception("Database save failed")


def add_user(user_id):
    user_id = int(user_id)
    now = datetime.now(DUSHANBE_TZ).isoformat()

    if user_id not in db["users"]:
        db["users"].append(user_id)
        db["joined_at"][str(user_id)] = now

    db["last_active"][str(user_id)] = now


# =========================================================
# KEYBOARDS
# =========================================================

def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "➕ Иловаи кино",
            callback_data="movie_add",
        )],
        [InlineKeyboardButton(
            "🗑 Нест кардани кино",
            callback_data="movie_delete",
        )],
        [InlineKeyboardButton(
            "📢 Пост гузоштан",
            callback_data="post_add",
        )],
        [InlineKeyboardButton(
            "⏰ Пости вақтдор",
            callback_data="post_schedule",
        )],
        [InlineKeyboardButton(
            "🗑 Нест кардани пост",
            callback_data="post_delete",
        )],
        [InlineKeyboardButton(
            "📊 Омори бот",
            callback_data="stats",
        )],
    ])


def is_admin(user_id):
    return int(user_id) == ADMIN_ID


def subscription_keyboard(missing, user_id):
    buttons = []

    for channel in missing:
        buttons.append([
            InlineKeyboardButton(
                "➕ Обуна: " + channel["name"],
                url=channel["url"],
            )
        ])

    if user_id not in db["instagram_confirmed"]:
        buttons.append([
            InlineKeyboardButton(
                "📸 Обуна ба Instagram",
                url=INSTAGRAM_URL,
            )
        ])

        buttons.append([
            InlineKeyboardButton(
                "✅ Ман обуна шудам",
                callback_data="instagram_confirm",
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "🔄 Санҷиши обуна",
            callback_data="check",
        )
    ])

    return InlineKeyboardMarkup(buttons)


# =========================================================
# SUBSCRIPTION
# =========================================================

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
    user_id,
):
    text = (
        "🎬 Барои дастрасӣ ба кино шартҳои "
        "зеринро иҷро кунед:\n\n"
    )

    for channel in missing:
        text += "❌ " + channel["name"] + "\n"

    if user_id not in db["instagram_confirmed"]:
        text += "❌ Instagram: @dunyo.kino90\n"

    if errors:
        text += (
            "\n⚠️ Баъзе каналҳоро санҷида натавонистам. "
            "Иҷозатҳои ботро санҷед."
        )
    else:
        text += (
            "\nПас аз иҷрои шартҳо "
            "«Санҷиши обуна»-ро пахш кунед."
        )

    text += (
        "\n\nℹ️ Instagram мустақим санҷида намешавад. "
        "Тасдиқ танҳо изҳороти корбарро сабт мекунад."
    )

    await message.reply_text(
        text,
        reply_markup=subscription_keyboard(
            missing,
            user_id,
        ),
    )


# =========================================================
# JOIN REQUEST
# =========================================================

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

    logging.info(
        "JOIN REQUEST SAVED | USER=%s",
        user_id,
    )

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


# =========================================================
# MOVIES
# =========================================================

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

    instagram_ok = (
        user_id in db["instagram_confirmed"]
    )

    if errors or missing or not instagram_ok:
        await show_subscription_status(
            update.message,
            missing,
            errors,
            user_id,
        )
        return

    await send_movie(
        update.effective_chat.id,
        context,
        code,
    )


async def instagram_confirm(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    if user_id not in db["instagram_confirmed"]:
        db["instagram_confirmed"].append(user_id)
        await save_database()

    code = context.user_data.get("movie_code")

    if not code:
        await query.message.reply_text(
            "✅ Тасдиқи шумо сабт шуд.\n"
            "Барои гирифтани кино тугмаи "
            "«Тамошо»-ро пахш кунед."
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
            user_id,
        )
        return

    await send_movie(
        query.message.chat_id,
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

    instagram_ok = (
        user_id in db["instagram_confirmed"]
    )

    if errors or missing or not instagram_ok:
        await show_subscription_status(
            query.message,
            missing,
            errors,
            user_id,
        )
        return

    await send_movie(
        query.message.chat_id,
        context,
        code,
    )


# =========================================================
# ADMIN STATS
# =========================================================

async def calculate_stats(context):
    users = list(set(db["users"]))
    semaphore = asyncio.Semaphore(3)

    async def check_one(user_id):
        async with semaphore:
            return await check_subscription(
                user_id,
                context,
            )

    results = await asyncio.gather(
        *(check_one(uid) for uid in users),
        return_exceptions=True,
    )

    telegram_ok = 0
    unknown = 0
    complete = 0

    for user_id, result in zip(users, results):
        if isinstance(result, Exception):
            unknown += 1
            continue

        missing, errors = result

        if errors:
            unknown += 1

        elif not missing:
            telegram_ok += 1

            if user_id in db["instagram_confirmed"]:
                complete += 1

    today = datetime.now(DUSHANBE_TZ).date()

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

    all_users = (
        set(db["users"])
        | set(db["request_users"])
    )

    return {
        "total": len(all_users),
        "started_users": len(set(db["users"])),
        "request_users": len(set(db["request_users"])),
        "telegram": telegram_ok,
        "instagram": len(
            set(db["instagram_confirmed"]) & set(users)
        ),
        "complete": complete,
        "incomplete": max(0, len(users) - complete),
        "unknown": unknown,
        "new_today": new_today,
        "active_today": active_today,
        "movies": len(db["movies"]),
        "requests": db["requests"],
        "posts": len(db["posts"]),
        "scheduled": sum(
            1 for post in db["posts"].values()
            if post.get("status") == "scheduled"
        ),
    }


# =========================================================
# POST MANAGEMENT
# =========================================================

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
    """
    Пост ба корбарони /start карда фиристода мешавад.
    Рӯйхати фиристодашудаҳо дар база нигоҳ дошта мешавад.
    """

    post_id = str(
        next(
            (
                key for key, value in db["posts"].items()
                if value is post
            ),
            "",
        )
    )

    if post_id and post_id in active_posts:
        logging.warning(
            "POST %s IS ALREADY RUNNING",
            post_id,
        )
        return 0, 0

    if post_id:
        active_posts.add(post_id)

    try:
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

                # Сабти маҳаллӣ баъди ҳар паём.
                # Нусхаи GitHub баъди ҳар 5 паёми нав.
                await save_database(
                    backup=(new_sent % BACKUP_EVERY == 0)
                )

                await asyncio.sleep(0.05)

            except Exception as error:
                failed += 1

                logging.warning(
                    "BROADCAST FAILED | USER=%s | %s",
                    user_id,
                    error,
                )

        post["sent_count"] = len(sent_ids)
        post["failed_count"] = failed
        post["status"] = "published"
        post["published_at"] = (
            datetime.now(DUSHANBE_TZ).isoformat()
        )

        await save_database(backup=True)

        logging.info(
            "POST FINISHED | SENT=%s | FAILED=%s",
            success,
            failed,
        )

        return success, failed

    finally:
        if post_id:
            active_posts.discard(post_id)


# =========================================================
# SCHEDULER
# =========================================================

async def scheduler_job(
    context: ContextTypes.DEFAULT_TYPE,
):
    now = datetime.now(DUSHANBE_TZ)

    for post_id, post in list(db["posts"].items()):
        status = post.get("status")

        if status not in ("scheduled", "publishing"):
            continue

        if post_id in active_posts:
            continue

        if status == "scheduled":
            try:
                publish_at = datetime.fromisoformat(
                    post["publish_at"]
                )

                if publish_at.tzinfo is None:
                    publish_at = publish_at.replace(
                        tzinfo=DUSHANBE_TZ
                    )

                if publish_at > now:
                    continue

            except Exception:
                logging.exception(
                    "INVALID POST TIME: %s",
                    post_id,
                )

                post["status"] = "failed"
                await save_database()
                continue

        try:
            logging.info(
                "STARTING POST %s",
                post_id,
            )

            success, failed = await broadcast_post_to_users(
                context,
                post,
            )

            logging.info(
                "POST %s | SENT=%s | FAILED=%s",
                post_id,
                success,
                failed,
            )

        except Exception:
            logging.exception(
                "SCHEDULED POST ERROR: %s",
                post_id,
            )


# =========================================================
# ADMIN POST COMMANDS
# =========================================================

async def begin_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    scheduled=False,
):
    context.user_data.clear()

    context.user_data["state"] = "post_content"
    context.user_data["post_scheduled"] = scheduled

    if scheduled:
        context.user_data["state"] = "post_time"

        await update.callback_query.message.reply_text(
            "⏰ Вақти нашрро фиристед:\n\n"
            "2026-12-10 18:30\n\n"
            "Вақт аз рӯи Душанбе (UTC+5) аст."
        )

    else:
        await update.callback_query.message.reply_text(
            "📢 Матн, сурат ё видеои постро фиристед.\n\n"
            "Пост ба корбарони оғозкардаи бот фиристода мешавад."
        )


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

    if context.user_data.get("post_scheduled"):
        post["status"] = "scheduled"
        post["publish_at"] = context.user_data["publish_at"]

        db["posts"][post_id] = post

        await save_database(backup=True)

        await message.reply_text(
            "✅ Пост барои вақти интихобшуда сабт шуд!\n\n"
            f"🆔 Рамзи пост: {post_id}\n"
            f"⏰ Вақт: {post['publish_at']}",
            reply_markup=admin_keyboard(),
        )

    else:
        post["status"] = "publishing"
        db["posts"][post_id] = post

        await save_database(backup=True)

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
                "Пешрафти сабтшуда нигоҳ дошта шуд."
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
                "DELETE FAILED: %s",
                error,
            )

    del db["posts"][str(post_id)]

    await save_database(backup=True)

    await update.effective_message.reply_text(
        f"✅ Пост {post_id} нест карда шуд.\n\n"
        f"🗑 Покшуда: {deleted}\n"
        f"⚠️ Пок нашуда: {failed}",
        reply_markup=admin_keyboard(),
    )


# =========================================================
# ADMIN CALLBACKS
# =========================================================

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
        await begin_post(
            update,
            context,
            scheduled=False,
        )

    elif action == "post_schedule":
        await begin_post(
            update,
            context,
            scheduled=True,
        )

    elif action == "post_delete":
        context.user_data.clear()
        context.user_data["state"] = "delete_post"

        await query.message.reply_text(
            "🗑 Рамзи постро фиристед."
        )

    elif action == "stats":
        await query.message.reply_text(
            "⏳ Омори бот ҳисоб карда мешавад..."
        )

        stats = await calculate_stats(context)

        text = (
            "📊 ОМОРИ БОТ\n\n"
            f"👥 Ҳамагӣ: {stats['total']}\n"
            f"🤖 Оғозкардагони бот: {stats['started_users']}\n"
            f"📩 Дархосткунандагони канал: {stats['request_users']}\n\n"
            f"✅ Telegram: {stats['telegram']}\n"
            f"📸 Instagram: {stats['instagram']}\n"
            f"🏆 Шартҳои пурра: {stats['complete']}\n"
            f"❌ Нопурра: {stats['incomplete']}\n"
            f"⚠️ Санҷида нашуда: {stats['unknown']}\n\n"
            f"🆕 Нав имрӯз: {stats['new_today']}\n"
            f"🟢 Фаъол имрӯз: {stats['active_today']}\n\n"
            f"🎬 Киноҳо: {stats['movies']}\n"
            f"📢 Постҳо: {stats['posts']}\n"
            f"⏰ Постҳои интизор: {stats['scheduled']}\n"
            f"🔎 Дархостҳои кино: {stats['requests']}\n\n"
            "ℹ️ Instagram мустақим санҷида намешавад."
        )

        await query.message.reply_text(
            text,
            reply_markup=admin_keyboard(),
        )


# =========================================================
# ADMIN MOVIE HANDLERS
# =========================================================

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

    if state == "post_time":
        try:
            publish_at = datetime.strptime(
                value,
                "%Y-%m-%d %H:%M",
            ).replace(tzinfo=DUSHANBE_TZ)

            if publish_at <= datetime.now(DUSHANBE_TZ):
                await update.message.reply_text(
                    "❌ Вақт бояд дар оянда бошад."
                )
                return

            context.user_data["publish_at"] = (
                publish_at.isoformat()
            )

            context.user_data["state"] = "post_content"

            await update.message.reply_text(
                "✅ Вақт қабул шуд.\n"
                "Акнун матн, сурат ё видео фиристед."
            )

        except ValueError:
            await update.message.reply_text(
                "❌ Формат нодуруст аст.\n"
                "Мисол: 2026-12-10 18:30"
            )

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

            await save_database(backup=True)

            await update.message.reply_text(
                f"✅ Кинои {code} нест карда шуд.",
                reply_markup=admin_keyboard(),
            )

        context.user_data.clear()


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

        await save_database(backup=True)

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


# =========================================================
# ERROR HANDLER
# =========================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logging.error(
        "BOT ERROR",
        exc_info=context.error,
    )

    try:
        await save_database(backup=False)
    except Exception:
        logging.exception("Error handler database save failed")


# =========================================================
# STARTUP AND SHUTDOWN
# =========================================================

async def post_init(app: Application):
    logging.info("==============================")
    logging.info("KINO BOT STARTED")
    logging.info("Movies: %s", len(db["movies"]))
    logging.info("Users: %s", len(db["users"]))
    logging.info("Requests: %s", len(db["pending_requests"]))
    logging.info("Posts: %s", len(db["posts"]))

    # Ҳангоми оғоз база нигоҳ дошта мешавад.
    await save_database(backup=True)

    # Барқарор кардани постҳои нотамом.
    for post_id, post in db["posts"].items():
        if post.get("status") == "publishing":
            logging.info(
                "POST %s WILL RESUME",
                post_id,
            )

    app.job_queue.run_repeating(
        scheduler_job,
        interval=SCHEDULER_INTERVAL,
        first=1,
        name="kino_post_scheduler",
    )

    logging.info("POST SCHEDULER STARTED")
    logging.info("==============================")


async def post_shutdown(app: Application):
    logging.info("KINO BOT SHUTTING DOWN")

    # Пеш аз қатъ база ба GitHub сабт мешавад.
    await save_database(backup=True)

    logging.info("FINAL DATABASE SAVE FINISHED")


# =========================================================
# MAIN
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN ёфт нашуд!"
        )

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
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
            instagram_confirm,
            pattern="^instagram_confirm$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            admin_buttons,
            pattern=(
                "^(movie_add|movie_delete|post_add|"
                "post_schedule|post_delete|stats)$"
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

    app.add_error_handler(error_handler)

    logging.info("POLLING STARTING")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()
