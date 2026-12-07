from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

DEFAULT_MASTER_MATERIAL = "ai-log-analysis-default-master-key"


class CredentialDecryptError(Exception):
    pass


class CredentialCipher:
    def __init__(self, master_key: str = "", key_version: int = 1) -> None:
        self.key_version = key_version
        self._fernet = Fernet(self._derive(master_key))

    @staticmethod
    def _derive(master_key: str) -> bytes:
        material = master_key or DEFAULT_MASTER_MATERIAL
        digest = hashlib.sha256(material.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            raise CredentialDecryptError("凭证解密失败") from exc


_cipher: CredentialCipher | None = None


def init_cipher(master_key: str, key_version: int) -> CredentialCipher:
    global _cipher
    _cipher = CredentialCipher(master_key, key_version)
    return _cipher


def get_cipher() -> CredentialCipher:
    if _cipher is None:
        raise RuntimeError("CredentialCipher 尚未初始化")
    return _cipher
