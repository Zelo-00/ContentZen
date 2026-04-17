"""Агент генерации контента через Claude API."""

import logging

import anthropic

from config.settings import settings

logger = logging.getLogger(__name__)

_client = anthropic.AsyncAnthropic(api_key=settings.claude_api_key)

MODEL = "claude-sonnet-4-20250514"
MAX_TOKENS = 4096


async def generate_text(prompt: str) -> str:
    """Отправить промт в Claude и вернуть текст ответа."""
    logger.info("Sending prompt to Claude (%d chars)", len(prompt))
    try:
        message = await _client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        text = message.content[0].text
        logger.info("Claude response received (%d chars)", len(text))
        return text
    except anthropic.APIError as e:
        logger.error("Claude API error: %s", e)
        raise


def parse_article(raw: str) -> tuple[str, str]:
    """Разделить ответ Claude на заголовок и HTML-тело."""
    lines = raw.strip().split("\n", 1)
    title = lines[0].strip().strip("#").strip()
    body = lines[1].strip() if len(lines) > 1 else ""
    return title, body
