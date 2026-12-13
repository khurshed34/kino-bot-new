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
    InlineKeyboardMarkup,
    InputMediaPhoto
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
COLLECTION_PAGE_SIZE = 8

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
        logger.warning("Admin notification error: %s", error)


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
    total = len(movie_codes)

    if total == 0:
        await context.bot.send_message(
            chat_id,
            "❌ Дар ин маҷмӯа кино нест."
        )
        return

    pages = (total + COLLECTION_PAGE_SIZE - 1) // COLLECTION_PAGE_SIZE
    page = max(0, min(page, pages - 1))

    start_index = page * COLLECTION_PAGE_SIZE
    selected = movie_codes[
        start_index:start_index + COLLECTION_PAGE_SIZE
    ]

    buttons = []

    for movie_code in selected:
        movie = db["movies"].get(str(movie_code))

        if not movie:
            continue

        buttons.append([
            InlineKeyboardButton(
                "🎬 " + movie.get("title", "Кино")[:45],
                callback_data=f"cm:{code}:{movie_code}"
            )
        ])

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️ Пеш",
                callback_data=f"cp:{code}:{page - 1}"
            )
        )

    if page < pages - 1:
        navigation.append(
            InlineKeyboardButton(
                "➡️ Баъдӣ",
                callback_data=f"cp:{code}:{page + 1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    await context.bot.send_message(
        chat_id,
        f"🎬 МАҶМӮАИ КИНОҲО\n\n"
        f"📽 Шумораи киноҳо: {total}\n"
        f"📄 Саҳифа: {page + 1}/{pages}\n\n"
        "👇 Кинои дилхоҳатонро интихоб кунед:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


async def collection_movie(update, context):
    query = update.callback_query
    await query.answer()

    try:
        _, collection_code, movie_code = query.data.split(":", 2)
    except ValueError:
        return

    missing = await check_subscription(
        query.from_user.id,
        context
    )

    if missing:
        context.user_data["movie_code"] = "C:" + collection_code
        context.user_data["selected_movie"] = movie_code

        await query.message.reply_text(
            "❗ Барои тамошои кино ба каналҳо обуна шавед:",
            reply_markup=sub_keyboard(missing)
        )
        return

    collection = db["collections"].get(collection_code.upper())

    if not collection or str(movie_code) not in [
        str(x) for x in collection.get("movies", [])
    ]:
        await query.message.reply_text(
            "❌ Ин кино дар маҷмӯа нест."
        )
        return

    await send_movie(
        query.message.chat_id,
        context,
        movie_code
    )


async def collection_page(update, context):
    query = update.callback_query
    await query.answer()

    try:
        _, code, page = query.data.split(":", 2)
        page = int(page)
    except (ValueError, TypeError):
        return

    await show_collection(
        query.message.chat_id,
        context,
        code,
        page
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


def series_keyboard(code, series):
    buttons = []

    episodes = series.get("episodes", {})

    for episode_number in sorted(
        episodes,
        key=lambda x: int(x) if str(x).isdigit() else 0
    ):
        buttons.append([
            InlineKeyboardButton(
                f"▶️ Серия {episode_number}",
                callback_data=f"ep:{code}:{episode_number}"
            )
        ])

    return InlineKeyboardMarkup(buttons)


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

    description = series.get("description", "")

    await context.bot.send_message(
        chat_id,
        f"📺 {series['title']}\n\n"
        f"{description}\n\n"
        f"🎞 Шумораи серияҳо: {len(episodes)}\n\n"
        "👇 Серияи дилхоҳро интихоб кунед:",
        reply_markup=series_keyboard(code, series)
    )


async def show_episode(update, context):
    query = update.callback_query
    await query.answer()

    try:
        _, code, number = query.data.split(":", 2)
    except ValueError:
        return

    missing = await check_subscription(
        query.from_user.id,
        context
    )

    if missing:
        await query.message.reply_text(
            "❗ Барои тамошои серия ба каналҳо обуна шавед:",
            reply_markup=sub_keyboard(missing)
        )
        return

    series = db["series"].get(code.upper())

    if not series:
        await query.message.reply_text(
            "❌ Сериал ёфт нашуд."
        )
        return

    episode = series.get("episodes", {}).get(number)

    if not episode:
        await query.message.reply_text(
            "❌ Ин серия ёфт нашуд."
        )
        return

    try:
        await context.bot.send_video(
            chat_id=query.message.chat_id,
            video=episode["file_id"],
            caption=(
                f"📺 {series['title']}\n"
                f"🎞 Серия {number}\n"
                f"🎬 {episode.get('title', '')}"
            )
        )

        db["requests"] += 1
        await save_database()

    except Exception as error:
        logger.error("Episode sending error: %s", error)

        await query.message.reply_text(
            "❌ Ҳангоми фиристодани серия хато шуд."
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

    missing = await check_subscription(user_id, context)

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

        selected = context.user_data.get("selected_movie")

        if selected:
            collection = db["collections"].get(collection_code, {})

            if str(selected) in [
                str(x) for x in collection.get("movies", [])
            ]:
                await send_movie(
                    query.message.chat_id,
                    context,
                    selected
                )

            context.user_data.pop("selected_movie", None)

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


async def create_post(update, context, post_type, file_id=None, text=""):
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
            logger.warning("Delete post error: %s", error)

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
    context.user_data["state"] = "batch_video"

    await update.effective_message.reply_text(
        "📹 Видеои пурраи кинои якумро фиристед."
    )


async def save_batch_movie(update, context):
    item = {
        "file_id": context.user_data.get("pending_file_id"),
        "title": context.user_data.get("title"),
        "description": context.user_data.get("description"),
        "poster_file_id": context.user_data.get("poster_file_id")
    }

    if not all(item.values()):
        await update.effective_message.reply_text(
            "❌ Маълумоти кино пурра нест."
        )
        return

    batch = context.user_data.setdefault("batch_movies", [])
    batch.append(item)

    context.user_data.pop("pending_file_id", None)
    context.user_data.pop("title", None)
    context.user_data.pop("description", None)
    context.user_data.pop("poster_file_id", None)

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
    batch = context.user_data.get("batch_movies", [])

    if not batch:
        await update.effective_message.reply_text(
            "❌ Ҳоло ягон кино илова нашудааст."
        )
        return

    query = update.callback_query
    await query.answer()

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
            "poster_file_id": item["poster_file_id"]
        }

        movie_codes.append(code)

    db["collections"][collection_code] = {
        "movies": movie_codes,
        "count": len(movie_codes)
    }

    await save_database()

    # Постерҳоро ба албомҳои то 10 аксӣ мефиристад.
    try:
        for start_index in range(0, len(batch), 10):
            chunk = batch[start_index:start_index + 10]

            if len(chunk) == 1:
                item = chunk[0]

                await context.bot.send_photo(
                    chat_id=MAIN_CHANNEL,
                    photo=item["poster_file_id"],
                    caption=(
                        f"🎬 {item['title']}\n\n"
                        f"{item['description'][:700]}"
                    )
                )

            else:
                media = []

                for index, item in enumerate(chunk):
                    caption = None

                    if index == 0:
                        caption = (
                            f"🎬 Киноҳои нав\n\n"
                            f"📽 Дар ин албом: {len(chunk)} кино"
                        )

                    media.append(
                        InputMediaPhoto(
                            media=item["poster_file_id"],
                            caption=caption
                        )
                    )

                await context.bot.send_media_group(
                    chat_id=MAIN_CHANNEL,
                    media=media
                )

        bot_info = await context.bot.get_me()

        watch_url = (
            f"https://t.me/{bot_info.username}"
            f"?start={collection_code}"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🎬 Тамошои киноҳо",
                    url=watch_url
                )
            ]
        ])

        await context.bot.send_message(
            chat_id=MAIN_CHANNEL,
            text=(
                "🍿 КИНОҲОИ НАВ\n\n"
                f"🎬 Шумораи киноҳо: {len(batch)}\n\n"
                "Барои дидани рӯйхати киноҳо ва интихоб кардан "
                "тугмаи зерро пахш кунед."
            ),
            reply_markup=keyboard
        )

    except Exception as error:
        logger.error("Batch publish error: %s", error)

        await query.message.reply_text(
            "❌ Ҳангоми нашри киноҳо хато шуд.\n\n"
            f"{error}\n\n"
            "Маълумоти киноҳо дар база нигоҳ дошта шудааст."
        )
        context.user_data.clear()
        return

    context.user_data.clear()

    await query.message.reply_text(
        "✅ ҲАМАИ КИНОҲО НАШР ШУДАНД!\n\n"
        f"🎬 Шумораи киноҳо: {len(batch)}\n"
        f"🔢 Рамзи маҷмӯа: {collection_code}\n\n"
        "📢 Пост дар канал нашр шуд.",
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
        await publish_batch(update, context)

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
        context.user_data.clear()
        context.user_data["batch_movies"] = []
        await begin_movie(update, context)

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
            logger.error("Storage error: %r", error)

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
        context.user_data["poster_file_id"] = (
            update.message.photo[-1].file_id
        )

        await save_batch_movie(update, context)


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
        await delete_post(update, context, value)

    elif state == "batch_title":
        context.user_data["title"] = value
        context.user_data["state"] = "batch_description"

        await update.message.reply_text(
            "📝 Маълумоти кӯтоҳ дар бораи кино нависед."
        )

    elif state == "batch_description":
        context.user_data["description"] = value
        context.user_data["state"] = "batch_poster"

        await update.message.reply_text(
            "🖼 Акнун постери кино (акс)-ро фиристед."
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
    logger.info("Movies loaded: %s", len(db["movies"]))
    logger.info("Collections loaded: %s", len(db["collections"]))
    logger.info("Series loaded: %s", len(db["series"]))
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
            show_episode,
            pattern="^ep:"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            collection_movie,
            pattern="^cm:"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            collection_page,
            pattern="^cp:"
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
