import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings


class CredentialCipher:
    def __init__(self) -> None:
        material = (settings.encryption_key or settings.secret_key).encode("utf-8")
        derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"autojob-credentials", info=b"v1").derive(material)
        self._fernet = Fernet(base64.urlsafe_b64encode(derived))

    def encrypt_json(self, payload: str) -> str:
        return self._fernet.encrypt(payload.encode("utf-8")).decode("utf-8")

    def decrypt_json(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Stored credentials cannot be decrypted with the current key.") from exc


@lru_cache
def get_cipher() -> CredentialCipher:
    return CredentialCipher()
