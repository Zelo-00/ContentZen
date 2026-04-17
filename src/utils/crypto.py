"""Утилиты шифрования на основе Fernet."""

import json
import os
from pathlib import Path

from cryptography.fernet import Fernet

from config.settings import settings

DATA_DIR = Path("data")


def _get_fernet() -> Fernet:
    return Fernet(settings.encryption_key.encode())


def save_credentials(user_id: int, login: str, password: str) -> Path:
    """Зашифровать и сохранить учётные данные в файл."""
    payload = json.dumps({"login": login, "password": password})
    encrypted = _get_fernet().encrypt(payload.encode())

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    filepath = DATA_DIR / f"zen_creds_{user_id}.enc"
    filepath.write_bytes(encrypted)
    return filepath


def load_credentials(user_id: int) -> dict | None:
    """Расшифровать и вернуть учётные данные. None, если файл не найден."""
    filepath = DATA_DIR / f"zen_creds_{user_id}.enc"
    if not filepath.exists():
        return None

    encrypted = filepath.read_bytes()
    decrypted = _get_fernet().decrypt(encrypted)
    return json.loads(decrypted)


def credentials_exist(user_id: int) -> bool:
    return (DATA_DIR / f"zen_creds_{user_id}.enc").exists()
