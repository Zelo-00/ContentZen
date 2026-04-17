"""Обработчики команд Telegram-бота."""

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.utils.crypto import save_credentials, credentials_exist
from src.core.agent import generate_text, parse_article
from src.core.prompt_engine import build_prompt, build_edit_prompt
from src.zen.publisher import ZenPublisher, ZenPublishError

logger = logging.getLogger(__name__)

# ── Состояния диалога авторизации ───────────────────────────────────────────
AUTH_LOGIN, AUTH_PASSWORD, AUTH_2FA = range(3)

# ── Состояния диалога статьи ────────────────────────────────────────────────
ARTICLE_TOPIC, ARTICLE_ACTION, ARTICLE_EDIT = range(10, 13)

CONVERSATION_TIMEOUT = 120

# Callback-данные кнопок
CB_PUBLISH = "article_publish"
CB_EDIT = "article_edit"
CB_CANCEL = "article_cancel"


# ── /start ──────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "Привет! Я ContentZen — бот для генерации и публикации статей в Яндекс.Дзен.\n\n"
        "Доступные команды:\n"
        "/auth_zen — авторизация в Яндекс.Дзен\n"
        "/new_article — создать и опубликовать статью\n"
    )
    await update.message.reply_text(text)


# ══════════════════════════════════════════════════════════════════════════════
# /auth_zen — диалог авторизации
# ══════════════════════════════════════════════════════════════════════════════

async def auth_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "Начинаем авторизацию в Яндекс.Дзен.\n"
        "Введите логин (email или телефон):"
    )
    return AUTH_LOGIN


async def auth_login(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["zen_login"] = update.message.text.strip()
    await update.message.delete()
    await update.message.reply_text("Логин принят. Введите пароль:")
    return AUTH_PASSWORD


async def auth_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["zen_password"] = update.message.text.strip()
    await update.message.delete()
    await update.message.reply_text(
        "Пароль принят. Введите код 2FA (если не используете — отправьте «нет»).\n"
        "Таймаут: 60 секунд."
    )
    return AUTH_2FA


async def auth_2fa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    code_2fa = update.message.text.strip()
    await update.message.delete()

    user_id = update.effective_user.id
    login = context.user_data.pop("zen_login")
    password = context.user_data.pop("zen_password")

    if code_2fa.lower() != "нет":
        context.user_data["zen_2fa"] = code_2fa

    save_credentials(user_id, login, password)

    await update.message.reply_text(
        "Данные зашифрованы и сохранены.\n"
        "Авторизация будет выполнена при первой публикации."
    )
    logger.info("Credentials saved for user %s", user_id)
    return ConversationHandler.END


async def auth_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("zen_login", None)
    context.user_data.pop("zen_password", None)
    await update.message.reply_text("Авторизация отменена.")
    return ConversationHandler.END


async def auth_timeout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("zen_login", None)
    context.user_data.pop("zen_password", None)


def get_auth_conversation() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("auth_zen", auth_start)],
        states={
            AUTH_LOGIN: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, auth_login),
            ],
            AUTH_PASSWORD: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, auth_password),
            ],
            AUTH_2FA: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, auth_2fa),
            ],
            ConversationHandler.TIMEOUT: [
                MessageHandler(filters.ALL, auth_timeout),
            ],
        },
        fallbacks=[CommandHandler("cancel", auth_cancel)],
        conversation_timeout=CONVERSATION_TIMEOUT,
    )


# ══════════════════════════════════════════════════════════════════════════════
# /new_article — генерация статьи
# ══════════════════════════════════════════════════════════════════════════════

def _article_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Опубликовать", callback_data=CB_PUBLISH),
            InlineKeyboardButton("Редактировать", callback_data=CB_EDIT),
            InlineKeyboardButton("Отмена", callback_data=CB_CANCEL),
        ]
    ])


async def article_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Введите тему статьи:")
    return ARTICLE_TOPIC


async def article_topic(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    topic = update.message.text.strip()
    await update.message.reply_text("Генерирую статью, подождите...")

    prompt = build_prompt(topic)
    raw = await generate_text(prompt)
    title, body = parse_article(raw)

    context.user_data["article_title"] = title
    context.user_data["article_body"] = body
    context.user_data["article_raw"] = raw

    # Telegram ограничивает сообщение 4096 символами — обрезаем превью
    preview = raw[:3900] + ("\n\n... (текст обрезан для превью)" if len(raw) > 3900 else "")

    await update.message.reply_text(
        f"<b>Статья сгенерирована:</b>\n\n{preview}",
        parse_mode="HTML",
        reply_markup=_article_keyboard(),
    )
    return ARTICLE_ACTION


async def article_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == CB_PUBLISH:
        user_id = update.effective_user.id
        title = context.user_data.get("article_title", "")
        body = context.user_data.get("article_body", "")

        if not credentials_exist(user_id):
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text(
                "Сначала выполните авторизацию: /auth_zen"
            )
            return ConversationHandler.END

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Публикую статью в Дзен, подождите...")

        try:
            publisher = ZenPublisher(user_id)
            article_url = await publisher.publish(user_id, title, body)
            await query.message.reply_text(
                f"Статья опубликована!\n{article_url}"
            )
        except ZenPublishError as e:
            if e.screenshot_path:
                await query.message.reply_photo(
                    photo=open(e.screenshot_path, "rb"),
                    caption=f"Ошибка: {e}",
                )
            else:
                await query.message.reply_text(f"Ошибка публикации: {e}")

        context.user_data.pop("article_title", None)
        context.user_data.pop("article_body", None)
        context.user_data.pop("article_raw", None)
        return ConversationHandler.END

    elif data == CB_EDIT:
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            "Опишите, что нужно изменить в статье:"
        )
        return ARTICLE_EDIT

    elif data == CB_CANCEL:
        context.user_data.pop("article_title", None)
        context.user_data.pop("article_body", None)
        context.user_data.pop("article_raw", None)
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Статья отменена.")
        return ConversationHandler.END

    return ARTICLE_ACTION


async def article_edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    instructions = update.message.text.strip()
    original = context.user_data.get("article_raw", "")

    await update.message.reply_text("Вношу правки, подождите...")

    prompt = build_edit_prompt(original, instructions)
    raw = await generate_text(prompt)
    title, body = parse_article(raw)

    context.user_data["article_title"] = title
    context.user_data["article_body"] = body
    context.user_data["article_raw"] = raw

    preview = raw[:3900] + ("\n\n... (текст обрезан для превью)" if len(raw) > 3900 else "")

    await update.message.reply_text(
        f"<b>Статья обновлена:</b>\n\n{preview}",
        parse_mode="HTML",
        reply_markup=_article_keyboard(),
    )
    return ARTICLE_ACTION


async def article_cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("article_title", None)
    context.user_data.pop("article_body", None)
    context.user_data.pop("article_raw", None)
    await update.message.reply_text("Создание статьи отменено.")
    return ConversationHandler.END


def get_article_conversation() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("new_article", article_start)],
        states={
            ARTICLE_TOPIC: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, article_topic),
            ],
            ARTICLE_ACTION: [
                CallbackQueryHandler(article_action),
            ],
            ARTICLE_EDIT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, article_edit),
            ],
        },
        fallbacks=[CommandHandler("cancel", article_cancel_cmd)],
        conversation_timeout=300,
    )
