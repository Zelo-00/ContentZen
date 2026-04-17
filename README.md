# ContentZen — Telegram-бот для публикации статей в Яндекс.Дзен

## Возможности

- Генерация статей через Claude API по заданной теме
- Редактирование статьи через диалог с ботом (многократные правки)
- Публикация в Яндекс.Дзен через Playwright + stealth (эмуляция браузера)
- Шифрование учётных данных Fernet (AES-128-CBC)
- Persistent browser context — сессия Дзен сохраняется между запусками
- Скриншоты при ошибках и капчах — отправляются в Telegram
- Docker-деплой на VPS

## Архитектура

```
src/
├── bot/
│   ├── main.py          — точка входа, запуск polling
│   └── handlers.py      — /start, /auth_zen, /new_article
├── core/
│   ├── agent.py         — вызов Claude API (AsyncAnthropic)
│   └── prompt_engine.py — построение промтов
├── zen/
│   └── publisher.py     — ZenPublisher (Playwright + stealth)
└── utils/
    └── crypto.py        — Fernet шифрование/дешифрование
config/
    └── settings.py      — pydantic-settings (.env)
data/
    ├── browser_profiles/ — persistent context Playwright
    ├── zen_creds_*.enc   — зашифрованные учётные данные
    └── screenshot_*.png  — скриншоты ошибок
```

## Деплой на чистый VPS

### 1. Подготовка сервера

```bash
# Обновить систему
sudo apt update && sudo apt upgrade -y

# Установить Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# Перелогиниться для применения группы docker
exit
```

### 2. Загрузка проекта

```bash
# Скопировать проект на сервер (scp, git clone, rsync и т.д.)
cd /opt
# Например:
# git clone <repo-url> contentzen
# или:
# scp -r ./project user@server:/opt/contentzen
cd contentzen
```

### 3. Настройка переменных окружения

```bash
cp .env.example .env
nano .env
```

Заполнить:

| Переменная | Описание | Как получить |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Токен Telegram-бота | @BotFather → /newbot |
| `CLAUDE_API_KEY` | Ключ API Anthropic | console.anthropic.com → API Keys |
| `ENCRYPTION_KEY` | Ключ шифрования Fernet | Команда ниже |

Сгенерировать `ENCRYPTION_KEY`:

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Если Python не установлен, можно сгенерировать после сборки контейнера:

```bash
docker compose run --rm bot python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 4. Запуск

```bash
docker compose up -d --build
```

### 5. Проверка

```bash
# Логи бота
docker compose logs -f bot

# Статус
docker compose ps
```

### 6. Использование в Telegram

1. `/start` — приветствие и список команд
2. `/auth_zen` — ввести логин, пароль и код 2FA для Яндекс.Дзен
3. `/new_article` — ввести тему → получить статью → кнопки:
   - **Опубликовать** — публикация в Дзен
   - **Редактировать** — описать правки, получить обновлённую версию
   - **Отмена** — отменить публикацию
4. `/cancel` — отмена текущего диалога в любой момент

### 7. Обновление

```bash
# Подтянуть изменения
git pull

# Пересобрать и перезапустить
docker compose up -d --build
```

### 8. Остановка

```bash
docker compose down
```

## Примечания

- Браузерные профили сохраняются в `data/browser_profiles/` — сессия Дзен переживает перезапуск контейнера
- Учётные данные зашифрованы AES и хранятся в `data/zen_creds_*.enc`
- При капче или 2FA-запросе бот отправит скриншот — решите вручную в браузере
- Селекторы редактора Дзен могут потребовать обновления при изменениях вёрстки
