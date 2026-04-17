"""Entry point for the Telegram bot."""

import html
import logging
import traceback

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

from config.settings import settings
from src.bot.handlers import cmd_start, get_auth_conversation, get_article_conversation

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Глобальный обработчик ошибок — логирует и уведомляет пользователя."""
    logger.error("Exception while handling an update:", exc_info=context.error)

    if isinstance(update, Update) and update.effective_message:
        tb = traceback.format_exception(None, context.error, context.error.__traceback__)
        short = html.escape(str(context.error))[:300]
        await update.effective_message.reply_text(
            f"Произошла ошибка: {short}\n\nПопробуйте ещё раз или обратитесь к администратору."
        )


def main() -> None:
    app = ApplicationBuilder().token(settings.telegram_bot_token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(get_auth_conversation())
    app.add_handler(get_article_conversation())
    app.add_error_handler(error_handler)

    logger.info("ContentZen bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
