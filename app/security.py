import base64
import hashlib
import hmac
import os
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request

from . import config, db

PBKDF2_ITERATIONS = 210_000


# ---------------------------------------------------------------- passwords

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, iterations, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


# ---------------------------------------------------------------- secret store

def _read_or_create(path, factory):
    config.ensure_dirs()
    if path.exists():
        return path.read_bytes().strip()
    value = factory()
    path.write_bytes(value)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return value


def _fernet() -> Fernet:
    key = _read_or_create(config.FERNET_KEY_PATH, lambda: Fernet.generate_key())
    return Fernet(key)


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError("Не удалось расшифровать сохранённый секрет") from exc


# ---------------------------------------------------------------- sessions

def _session_key() -> bytes:
    return _read_or_create(config.SESSION_KEY_PATH, lambda: secrets.token_bytes(32))


def make_token(username: str, ttl_seconds: int = 7 * 24 * 3600) -> str:
    expires = int(time.time()) + ttl_seconds
    payload = f"{username}|{expires}"
    signature = hmac.new(_session_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{signature}".encode("utf-8")).decode("ascii")


def read_token(token: str):
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        username, expires, signature = decoded.rsplit("|", 2)
        payload = f"{username}|{expires}"
        expected = hmac.new(_session_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        if int(expires) < time.time():
            return None
        return username
    except (ValueError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------- auth deps

def _basic_credentials(request: Request):
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return None
    try:
        raw = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
        username, password = raw.split(":", 1)
        return username, password
    except (ValueError, UnicodeDecodeError):
        return None


def _authenticate(username: str, password: str):
    user = db.q1("SELECT * FROM users WHERE username=?", (username,))
    if user and verify_password(password, user["password_hash"]):
        return user
    return None


async def current_user(request: Request) -> dict:
    credentials = _basic_credentials(request)
    if credentials:
        user = _authenticate(*credentials)
        if user:
            return user
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")

    token = request.cookies.get("mss_session")
    if token:
        username = read_token(token)
        if username:
            user = db.q1("SELECT * FROM users WHERE username=?", (username,))
            if user:
                return user
    raise HTTPException(status_code=401, detail="Требуется авторизация")


def require_role(minimum: str):
    async def dependency(user: dict = Depends(current_user)) -> dict:
        if config.ROLE_RANK.get(user["role"], 0) < config.ROLE_RANK[minimum]:
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        return user

    return dependency
