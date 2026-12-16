
import os
import json
import base64
import asyncio
import logging
import urllib.request
import urllib.error
import time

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
BACKUP_INTERVAL = 300

backup_lock = asyncio.Lock()
last_backup_time = 0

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
    default = {
        "movies": {},
        "series": {},
        "collections": {},
        "next_collection_id": 101,
        "users": [],
        "requests": 0,
        "pending_requests": {},
        "request_users": [],
        "posts": {},
        "next_post_id": 1
    }

    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            for key, value in default.items():
                data.setdefault(key, value)

            return data

    except Exception as error:
        logger.warning("Database load error: %s", error)

    return default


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


# =====================================================
# GITHUB BACKUP
# =====================================================

def github_backup(snapshot):
    if not GITHUB_TOKEN:
        logger.warning("GITHUB_TOKEN ёфт нашуд.")
        return False

    url = (
        f"https://api.github.com/repos/{REPOSITORY}"
        f"/contents/{DB_FILE}"
    )

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    for attempt in range(5):

        try:
            sha = None

            read_url = f"{url}?ref={BRANCH}"

            req = urllib.request.Request(
                read_url,
                headers=headers
            )

            try:
                with urllib.request.urlopen(
                    req,
                    timeout=30
                ) as response:

                    result = json.loads(response.read())
                    sha = result.get("sha")

            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise

            payload = {
                "message": "Automatic Kino Bot database backup",
                "content": base64.b64encode(
                    snapshot.encode("utf-8")
                ).decode("utf-8"),
                "branch": BRANCH
            }

            if sha:
                payload["sha"] = sha

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="PUT"
            )

            with urllib.request.urlopen(
                req,
                timeout=30
            ) as response:

                logger.info(
                    "GitHub backup successful: %s",
                    response.status
                )

                return True

        except Exception as error:

            logger.warning(
                "Backup attempt %s failed: %s",
                attempt + 1,
                error
            )

            time.sleep(5 * (attempt + 1))

    logger.error("All GitHub backup attempts failed.")
    return False


async def save_database(force_backup=False):

    global last_backup_time

    async with backup_lock:

        try:
            save_local()
            logger.info("Local database saved.")

        except Exception:
            logger.exception("Local database save failed.")
            return False

        current_time = time.monotonic()

        if (
            not force_backup
            and current_time - last_backup_time < BACKUP_INTERVAL
        ):
            return True

        snapshot = json.dumps(
            db,
            ensure_ascii=False,
            indent=2
        )

        success = await asyncio.to_thread(
            github_backup,
            snapshot
        )

        if success:
            last_backup_time = time.monotonic()

        return success


# =====================================================
# AUTOMATIC BACKUP
# =====================================================

async def automatic_backup(app):

    logger.info("Automatic backup system started.")

    while True:

        try:
            await asyncio.sleep(BACKUP_INTERVAL)

            logger.info("Starting automatic database backup.")

            success = await save_database(
                force_backup=True
            )

            if success:
                logger.info("Automatic backup completed.")
            else:
                logger.error("Automatic backup unsuccessful.")

        except asyncio.CancelledError:
            logger.info("Automatic backup task stopped.")
            raise

        except Exception:
            logger.exception("Automatic backup error.")


async def post_shutdown(app):

    logger.info("KINO BOT SHUTTING DOWN")

    task = app.bot_data.get("backup_task")

    if task:

        task.cancel()

        try:
            await task

        except asyncio.CancelledError:
            pass

    try:
        success = await save_database(
            force_backup=True
        )

        if success:
            logger.info("Final database backup completed.")
        else:
            logger.error("Final database backup failed.")

    except Exception:
        logger.exception("Final backup error.")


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
                chat_id=channel["id"],
                user_id=user_id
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

        except Exception as error:

            logger.warning(
                "Subscription check error for %s: %s",
                channel["id"],
                error
            )

        if channel["id"] == REQUEST_CHANNEL:

            pending = db.get(
                "pending_requests", {}
            ).get(str(user_id), {})

            if (
                pending.get("status") == "pending"
                and pending.get("chat_id") == REQUEST_CHANNEL
            ):
                continue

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

async def join_request_handler(update, context):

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

        logger.error(
            "Movie sending error: %s",
            error
        )

        await context.bot.send_message(
            chat_id,
            "❌ Ҳангоми фиристодани кино хато шуд."
        )


def create_movie_code():

    numbers = [
        int(x)
        for x in db["movies"]
        if str(x).isdigit()
    ]

    return str(max(numbers, default=100) + 1)


# =====================================================
# COLLECTIONS
# =====================================================

def create_collection_code():

    number = int(db.get("next_collection_id", 101))

    db["next_collection_id"] = number + 1

    return "C" + str(number)


async def show_collection(chat_id, context, code, page=0):

    collection = db["collections"].get(str(code).upper())

    if not collection:

        await context.bot.send_message(
            chat_id,
            "❌ Маҷмӯаи киноҳо ёфт нашуд."
        )

        return

    movie_codes = collection.get("movies", [])

    if not movie_codes:

        await context.bot.send_message(
            chat_id,
            "❌ Дар ин маҷмӯа кино нест."
        )

        return

    await context.bot.send_message(
        chat_id,
        "🎬 ФИРИСТОДАНИ КИНОҲО ОҒОЗ ШУД!\n\n"
        f"📽 Ҳамагӣ: {len(movie_codes)} кино\n\n"
        "⏳ Лутфан интизор шавед..."
    )

    sent = 0
    failed = 0

    for movie_code in movie_codes:

        movie = db["movies"].get(str(movie_code))

        if not movie:
            failed += 1
            continue

        try:

            await context.bot.send_video(
                chat_id=chat_id,
                video=movie["file_id"],
                caption=movie.get("title", "🎬 Кино")
            )

            db["requests"] += 1
            sent += 1

            await asyncio.sleep(0.3)

        except Exception as error:

            failed += 1

            logger.error(
                "Collection movie sending error: %s",
                error
            )

    await save_database()

    await context.bot.send_message(
        chat_id,
        "✅ ФИРИСТОДАНИ КОЛЛЕКСИЯ АНҶОМ ЁФТ!\n\n"
        f"📨 Фиристода шуд: {sent}\n"
        f"❌ Хато: {failed}"
    )


# =====================================================
# SERIES
# =====================================================

def create_series_code():

    numbers = []

    for code in db["series"]:

        value = str(code).upper()

        if value.startswith("S") and value[1:].isdigit():
            numbers.append(int(value[1:]))

    return "S" + str(max(numbers, default=100) + 1)


async def show_series(chat_id, context, code):

    series = db["series"].get(str(code).upper())

    if not series:

        await context.bot.send_message(
            chat_id,
            "❌ Ин сериал ёфт нашуд."
        )

        return

    episodes = series.get("episodes", {})

    if not episodes:

        await context.bot.send_message(
            chat_id,
            f"📺 {series['title']}\n\n"
            "Ҳоло серияҳо илова нашудаанд."
        )

        return

    await context.bot.send_message(
        chat_id,
        f"📺 {series['title']}\n\n"
        f"🎞 Ҳамагӣ: {len(episodes)} серия\n\n"
        "⏳ Ҳамаи серияҳо фиристода мешаванд..."
    )

    sorted_episodes = sorted(
        episodes.items(),
        key=lambda x: (
            int(x[0]) if str(x[0]).isdigit() else 0
        )
    )

    sent = 0
    failed = 0

    for number, episode in sorted_episodes:

        try:

            await context.bot.send_video(
                chat_id=chat_id,
                video=episode["file_id"],
                caption=(
                    f"📺 {series['title']}\n"
                    f"🎞 Серия {number}\n"
                    f"🎬 {episode.get('title', '')}"
                )
            )

            db["requests"] += 1
            sent += 1

            await asyncio.sleep(0.3)

        except Exception as error:

            failed += 1

            logger.error(
                "Episode sending error: %s",
                error
            )

    await save_database()

    await context.bot.send_message(
        chat_id,
        "✅ ФИРИСТОДАНИ СЕРИЯҲО АНҶОМ ЁФТ!\n\n"
        f"📨 Фиристода шуд: {sent}\n"
        f"❌ Хато: {failed}"
    )


# =====================================================
# START
# =====================================================

async def start(update, context):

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

    missing = await check_subscription(
        user_id,
        context
    )

    if missing:

        context.user_data["movie_code"] = code

        await update.message.reply_text(
            "❗ Барои гирифтани кино ё сериал ба ҳамаи каналҳо обуна шавед:",
            reply_markup=sub_keyboard(missing)
        )

        return

    if code.upper().startswith("S"):

        await show_series(
            update.effective_chat.id,
            context,
            code.upper()
        )

    elif code.upper().startswith("C"):

        await show_collection(
            update.effective_chat.id,
            context,
            code.upper()
        )

    else:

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
            "❌ Рамзи кино ёфт нашуд."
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

    if str(code).upper().startswith("S"):

        await show_series(
            query.message.chat_id,
            context,
            code.upper()
        )

    elif str(code).upper().startswith("C:"):

        collection_code = str(code).split(":", 1)[1]

        await show_collection(
            query.message.chat_id,
            context,
            collection_code
        )

        context.user_data.pop(
            "selected_movie",
            None
        )

    elif str(code).upper().startswith("C"):

        await show_collection(
            query.message.chat_id,
            context,
            code.upper()
        )

    else:

        await send_movie(
            query.message.chat_id,
            context,
            code
        )

    context.user_data.pop("movie_code", None)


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
        f"❌ Хато: {failed}",
        reply_markup=admin_keyboard()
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
        f"❌ Хато: {failed}",
        reply_markup=admin_keyboard()
    )


# =====================================================
# BATCH MOVIE ADDING
# =====================================================

async def begin_movie(update, context):

    context.user_data.clear()

    context.user_data["state"] = "batch_video"
    context.user_data["batch_movies"] = []

    context.user_data.pop(
        "batch_poster_file_id",
        None
    )

    context.user_data.pop(
        "batch_poster_type",
        None
    )

    await update.effective_message.reply_text(
        "📹 Видеои кинои якумро фиристед."
    )


async def save_batch_movie(update, context):

    poster = context.user_data.get(
        "batch_poster_file_id"
    )

    poster_type = context.user_data.get(
        "batch_poster_type",
        "photo"
    )

    item = {
        "file_id": context.user_data.get("pending_file_id"),
        "title": context.user_data.get("title"),
        "description": context.user_data.get("description"),
        "poster_file_id": poster,
        "poster_type": poster_type
    }

    if not all(item.values()):

        await update.effective_message.reply_text(
            "❌ Маълумоти кино пурра нест."
        )

        return

    batch = context.user_data.setdefault(
        "batch_movies",
        []
    )

    batch.append(item)

    context.user_data.pop("pending_file_id", None)
    context.user_data.pop("title", None)
    context.user_data.pop("description", None)

    context.user_data["state"] = "batch_wait"

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Кинои дигар",
                callback_data="batch_more"
            )
        ],
        [
            InlineKeyboardButton(
                "✅ Анҷом ва нашр",
                callback_data="batch_publish"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Бекор кардан",
                callback_data="batch_cancel"
            )
        ]
    ])

    await update.effective_message.reply_text(
        f"✅ Кино қабул шуд!\n\n"
        f"🎬 Ном: {item['title']}\n"
        f"📦 Ҳамагӣ ҷамъ шуд: {len(batch)} кино\n\n"
        "Кинои дигар илова кунед ё нашрро анҷом диҳед.",
        reply_markup=keyboard
    )


async def publish_batch(update, context):

    query = update.callback_query

    await query.answer()

    if not is_admin(query.from_user.id):
        return

    batch = context.user_data.get(
        "batch_movies",
        []
    )

    if not batch:

        await query.message.reply_text(
            "❌ Ҳоло ягон кино илова нашудааст."
        )

        return

    poster = context.user_data.get(
        "batch_poster_file_id"
    )

    poster_type = context.user_data.get(
        "batch_poster_type",
        "photo"
    )

    if not poster:

        await query.message.reply_text(
            "❌ Постери асосӣ ёфт нашуд."
        )

        return

    await query.message.reply_text(
        f"⏳ Нашри {len(batch)} кино оғоз шуд..."
    )

    collection_code = create_collection_code()

    movie_codes = []

    for item in batch:

        code = create_movie_code()

        db["movies"][code] = {
            "file_id": item["file_id"],
            "title": item["title"],
            "description": item["description"],
            "poster_file_id": poster,
            "poster_type": poster_type
        }

        movie_codes.append(code)

    db["collections"][collection_code] = {
        "movies": movie_codes,
        "count": len(movie_codes)
    }

    await save_database()

    try:

        bot_info = await context.bot.get_me()

        watch_url = (
            f"https://t.me/{bot_info.username}"
            f"?start={collection_code}"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🎬 ТАМОШОИ КИНОҲО",
                    url=watch_url
                )
            ]
        ])

        movie_list = "\n".join(
            f"{i + 1}. 🎬 {item['title']}"
            for i, item in enumerate(batch)
        )

        caption = (
            "🍿 КИНОҲОИ НАВ\n\n"
            f"{movie_list}\n\n"
            f"📽 Ҳамагӣ: {len(batch)} кино\n\n"
            "👇 Барои тамошои ҳамаи киноҳо "
            "тугмаи зерро пахш кунед."
        )

        if poster_type == "video":

            await context.bot.send_video(
                chat_id=MAIN_CHANNEL,
                video=poster,
                caption=caption[:1024],
                reply_markup=keyboard
            )

        else:

            await context.bot.send_photo(
                chat_id=MAIN_CHANNEL,
                photo=poster,
                caption=caption[:1024],
                reply_markup=keyboard
            )

    except Exception as error:

        logger.error(
            "Batch publish error: %s",
            error
        )

        await query.message.reply_text(
            "❌ Ҳангоми нашри киноҳо хато шуд.\n\n"
            f"{error}\n\n"
            "Киноҳо дар база нигоҳ дошта шуданд."
        )

        context.user_data.clear()

        return

    total = len(batch)

    context.user_data.clear()

    await query.message.reply_text(
        "✅ ҲАМАИ КИНОҲО НАШР ШУДАНД!\n\n"
        f"🎬 Шумораи киноҳо: {total}\n"
        f"🔢 Рамзи маҷмӯа: {collection_code}\n\n"
        "📢 Дар канал як пост нашр шуд.",
        reply_markup=admin_keyboard()
    )


async def batch_buttons(update, context):

    query = update.callback_query

    await query.answer()

    if not is_admin(query.from_user.id):
        return

    if query.data == "batch_more":

        context.user_data["state"] = "batch_video"

        await query.message.reply_text(
            "📹 Видеои кинои навбатиро фиристед."
        )

    elif query.data == "batch_publish":

        await publish_batch(
            update,
            context
        )

    elif query.data == "batch_cancel":

        context.user_data.clear()

        await query.message.reply_text(
            "❌ Ҷамъ кардани киноҳо бекор шуд.",
            reply_markup=admin_keyboard()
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

        await begin_movie(
            update,
            context
        )

    elif query.data == "delete":

        context.user_data.clear()

        context.user_data["state"] = "delete"

        await query.message.reply_text(
            "Рамзи киноеро, ки нест кардан мехоҳед, фиристед."
        )

    elif query.data == "post_add":

        context.user_data.clear()

        context.user_data["state"] = "post_content"

        await query.message.reply_text(
            "📢 Матн, акс ё видеои постро фиристед.\n\n"
            "Пост ба ҳамаи истифодабарандагони бот фиристода мешавад."
        )

    elif query.data == "post_delete":

        context.user_data.clear()

        if not db["posts"]:

            await query.message.reply_text(
                "❌ Ҳоло пост мавҷуд нест."
            )

            return

        context.user_data["state"] = "post_delete"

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
            f"📦 Маҷмӯаҳо: {len(db['collections'])}\n"
            f"📺 Сериалҳо: {len(db['series'])}\n"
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

    if state == "batch_poster":

        context.user_data["batch_poster_file_id"] = (
            update.message.video.file_id
        )

        context.user_data["batch_poster_type"] = "video"

        await update.message.reply_text(
            "✅ Видеои постер қабул шуд!"
        )

        await save_batch_movie(
            update,
            context
        )

        return

    if state == "post_content":

        await create_post(
            update,
            context,
            "video",
            file_id=update.message.video.file_id,
            text=update.message.caption or ""
        )

        return

    if state == "batch_video":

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

            context.user_data["state"] = "batch_title"

            await update.message.reply_text(
                "✅ Видео дар канали нигоҳдорӣ сабт шуд.\n\n"
                "📝 Акнун номи киноро нависед."
            )

        except Exception as error:

            logger.error(
                "Storage error: %r",
                error
            )

            await update.message.reply_text(
                f"❌ Хатои фиристодани видео:\n{error}"
            )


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

    if state == "batch_poster":

        context.user_data["batch_poster_file_id"] = (
            update.message.photo[-1].file_id
        )

        context.user_data["batch_poster_type"] = "photo"

        await update.message.reply_text(
            "✅ Постер қабул шуд!"
        )

        await save_batch_movie(
            update,
            context
        )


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

    elif state == "batch_title":

        context.user_data["title"] = value

        context.user_data["state"] = "batch_description"

        await update.message.reply_text(
            "📝 Маълумоти кӯтоҳ дар бораи кино нависед."
        )

    elif state == "batch_description":

        context.user_data["description"] = value

        if not context.user_data.get("batch_poster_file_id"):

            context.user_data["state"] = "batch_poster"

            await update.message.reply_text(
                "🖼 Акнун постери асосиро ҳамчун акс ё видео фиристед."
            )

        else:

            await save_batch_movie(
                update,
                context
            )

    elif state == "delete":

        code = value

        if code in db["movies"]:

            del db["movies"][code]

            for collection in db["collections"].values():

                collection["movies"] = [
                    x for x in collection.get("movies", [])
                    if str(x) != str(code)
                ]

            await save_database()

            await update.message.reply_text(
                f"✅ Кинои {code} нест карда шуд.",
                reply_markup=admin_keyboard()
            )

        else:

            await update.message.reply_text(
                "❌ Ин рамз ёфт нашуд."
            )

        context.user_data.clear()


# =====================================================
# COMMANDS
# =====================================================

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
        "❌ Амалиёт бекор карда шуд.",
        reply_markup=admin_keyboard()
    )


# =====================================================
# STARTUP
# =====================================================

async def post_init(app):

    logger.info("KINO BOT STARTED")

    logger.info(
        "Movies loaded: %s",
        len(db["movies"])
    )

    logger.info(
        "Collections loaded: %s",
        len(db["collections"])
    )

    logger.info(
        "Series loaded: %s",
        len(db["series"])
    )

    logger.info(
        "Users loaded: %s",
        len(db["users"])
    )

    logger.info(
        "Posts loaded: %s",
        len(db["posts"])
    )

    logger.info(
        "Join requests: %s",
        len(db["request_users"])
    )

    app.bot_data["backup_task"] = asyncio.create_task(
        automatic_backup(app)
    )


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
        CommandHandler("cancel", cancel_command)
    )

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
            batch_buttons,
            pattern="^batch_"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            admin_buttons,
            pattern="^(add|delete|stats|post_add|post_delete)$"
        )
    )

    app.add_handler(
        MessageHandler(
            filters.VIDEO,
            admin_video
        )
    )

    app.add_handler(
        MessageHandler(
            filters.PHOTO,
            admin_photo
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            admin_text
        )
    )

    logger.info("Starting Telegram polling...")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
