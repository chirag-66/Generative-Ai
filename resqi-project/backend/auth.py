import hashlib
import hmac
import os
import secrets

import database


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    iterations = 200_000
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{iterations}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        iterations_str, salt_hex, hash_hex = stored_hash.split("$")
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False

    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(derived, expected)


class AuthError(Exception):
    pass


def signup(name: str, email: str, password: str) -> str:
    email = email.strip().lower()

    if not name or not email or not password:
        raise AuthError("Name, email, and password are all required.")

    if len(password) < 6:
        raise AuthError("Password must be at least 6 characters.")

    existing = database.get_user_by_email(email)
    if existing:
        raise AuthError("An account with this email already exists.")

    password_hash = hash_password(password)
    user_id = database.create_user(name, email, password_hash)

    token = secrets.token_urlsafe(32)
    database.create_session(token, user_id)
    return token


def login(email: str, password: str) -> str:
    email = email.strip().lower()
    user = database.get_user_by_email(email)

    if not user or not verify_password(password, user["password_hash"]):
        raise AuthError("Invalid email or password.")

    token = secrets.token_urlsafe(32)
    database.create_session(token, user["id"])
    return token


def logout(token: str):
    database.delete_session(token)


def get_current_user(token: str):
    if not token:
        return None
    return database.get_session_user(token)