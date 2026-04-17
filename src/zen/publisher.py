"""Публикация статей в Яндекс.Дзен через Playwright + stealth."""

import asyncio
import logging
from pathlib import Path

from playwright.async_api import async_playwright, Page, BrowserContext
from playwright_stealth import stealth_async

from src.utils.crypto import load_credentials

logger = logging.getLogger(__name__)

DATA_DIR = Path("data")
PROFILES_DIR = DATA_DIR / "browser_profiles"

# Таймауты (мс)
NAV_TIMEOUT = 30_000
ACTION_TIMEOUT = 10_000


class ZenPublishError(Exception):
    """Ошибка публикации — содержит путь к скриншоту, если есть."""

    def __init__(self, message: str, screenshot_path: str | None = None):
        super().__init__(message)
        self.screenshot_path = screenshot_path


class ZenPublisher:
    """Публикует статьи в Яндекс.Дзен, эмулируя действия пользователя."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.profile_dir = PROFILES_DIR / str(user_id)
        self.profile_dir.mkdir(parents=True, exist_ok=True)

    async def _take_screenshot(self, page: Page, name: str) -> str:
        path = DATA_DIR / f"screenshot_{self.user_id}_{name}.png"
        await page.screenshot(path=str(path), full_page=True)
        logger.info("Screenshot saved: %s", path)
        return str(path)

    async def _login(self, page: Page) -> None:
        """Авторизация через Яндекс ID."""
        creds = load_credentials(self.user_id)
        if not creds:
            raise ZenPublishError("Учётные данные не найдены. Выполните /auth_zen.")

        login = creds["login"]
        password = creds["password"]

        logger.info("Navigating to Yandex login for user %s", self.user_id)
        await page.goto("https://passport.yandex.ru/auth", wait_until="networkidle",
                        timeout=NAV_TIMEOUT)
        await asyncio.sleep(1)

        # Ввод логина
        login_input = page.locator("#passp-field-login")
        await login_input.wait_for(state="visible", timeout=ACTION_TIMEOUT)
        await login_input.click()
        await login_input.fill("")
        await page.keyboard.type(login, delay=50)
        await asyncio.sleep(0.5)

        # Кнопка "Войти"
        await page.locator("button[type='submit']").click()
        await asyncio.sleep(2)

        # Ввод пароля
        passwd_input = page.locator("#passp-field-passwd")
        await passwd_input.wait_for(state="visible", timeout=ACTION_TIMEOUT)
        await passwd_input.click()
        await page.keyboard.type(password, delay=50)
        await asyncio.sleep(0.5)

        await page.locator("button[type='submit']").click()
        await asyncio.sleep(3)

        # Проверка на 2FA или капчу
        if page.url and "challenge" in page.url:
            screenshot = await self._take_screenshot(page, "2fa_challenge")
            raise ZenPublishError(
                "Требуется подтверждение (2FA/капча). Скриншот прилагается.",
                screenshot_path=screenshot,
            )

        logger.info("Login completed for user %s", self.user_id)

    async def _is_logged_in(self, page: Page) -> bool:
        """Проверить, авторизован ли пользователь в Дзене."""
        await page.goto("https://dzen.ru/profile/editor", wait_until="networkidle",
                        timeout=NAV_TIMEOUT)
        await asyncio.sleep(2)
        # Если редирект на страницу логина — не авторизован
        return "passport" not in page.url and "auth" not in page.url

    async def publish(self, user_id: int, title: str, content_html: str) -> str:
        """
        Опубликовать статью в Дзен.

        Возвращает URL опубликованной статьи.
        Бросает ZenPublishError при ошибке (со скриншотом).
        """
        async with async_playwright() as pw:
            context: BrowserContext = await pw.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=True,
                viewport={"width": 1280, "height": 800},
                locale="ru-RU",
                timezone_id="Europe/Moscow",
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                ],
            )

            page = context.pages[0] if context.pages else await context.new_page()
            await stealth_async(page)

            try:
                # 1. Проверяем авторизацию
                if not await self._is_logged_in(page):
                    logger.info("Not logged in, performing login...")
                    await self._login(page)
                    # После логина переходим в редактор
                    await page.goto("https://dzen.ru/profile/editor",
                                    wait_until="networkidle", timeout=NAV_TIMEOUT)
                    await asyncio.sleep(2)

                # 2. Нажимаем «Создать» / «Новая статья»
                logger.info("Opening new article editor...")
                create_btn = page.locator(
                    "a[href*='editor/new'], "
                    "button:has-text('Создать'), "
                    "button:has-text('Новая статья'), "
                    "a:has-text('Создать')"
                ).first
                await create_btn.wait_for(state="visible", timeout=ACTION_TIMEOUT)
                await create_btn.click()
                await asyncio.sleep(3)

                # Если открылось меню с выбором типа — выбираем «Статья»
                article_option = page.locator(
                    "button:has-text('Статья'), "
                    "a:has-text('Статья'), "
                    "[data-type='article']"
                ).first
                if await article_option.is_visible():
                    await article_option.click()
                    await asyncio.sleep(2)

                # 3. Вводим заголовок
                logger.info("Typing title...")
                title_area = page.locator(
                    "[contenteditable][placeholder*='аголовок'], "
                    "textarea[placeholder*='аголовок'], "
                    "[contenteditable].article-editor__title, "
                    "[data-placeholder*='аголовок']"
                ).first
                await title_area.wait_for(state="visible", timeout=ACTION_TIMEOUT)
                await title_area.click()
                await page.keyboard.type(title, delay=30)
                await asyncio.sleep(1)

                # 4. Вводим тело статьи
                logger.info("Typing article body...")
                # Переход в область контента — Tab или клик
                body_area = page.locator(
                    "[contenteditable].article-editor__content, "
                    "[contenteditable][data-contents], "
                    "[role='textbox']"
                ).first

                if await body_area.is_visible():
                    await body_area.click()
                else:
                    await page.keyboard.press("Tab")
                    await asyncio.sleep(0.5)

                # Вставляем HTML через буфер обмена
                await page.evaluate(
                    """(html) => {
                        const el = document.querySelector(
                            '[contenteditable].article-editor__content, '
                            + '[contenteditable][data-contents], '
                            + '[role="textbox"]'
                        );
                        if (el) {
                            el.focus();
                            document.execCommand('insertHTML', false, html);
                        }
                    }""",
                    content_html,
                )
                await asyncio.sleep(2)

                # 5. Нажимаем «Опубликовать»
                logger.info("Publishing...")
                publish_btn = page.locator(
                    "button:has-text('Опубликовать'), "
                    "button:has-text('Publish')"
                ).first
                await publish_btn.wait_for(state="visible", timeout=ACTION_TIMEOUT)
                await publish_btn.click()
                await asyncio.sleep(5)

                # Если есть дополнительное подтверждение
                confirm_btn = page.locator("button:has-text('Опубликовать')").first
                if await confirm_btn.is_visible():
                    await confirm_btn.click()
                    await asyncio.sleep(5)

                # 6. Пытаемся получить ссылку на статью
                article_url = page.url
                logger.info("Article published: %s", article_url)

                return article_url

            except ZenPublishError:
                raise
            except Exception as e:
                screenshot = await self._take_screenshot(page, "error")
                logger.error("Publish failed: %s", e, exc_info=True)
                raise ZenPublishError(
                    f"Ошибка при публикации: {e}",
                    screenshot_path=screenshot,
                )
            finally:
                await context.close()
