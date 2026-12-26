"""Garmin Personal API Key 与 24 小时访问令牌的本机存储。

macOS 上使用系统钥匙串（``/usr/bin/security`` 操作通用密码项）：密文由系统保护，应用不落盘
明文 Key / Token。Token 记录带 API Key 的 SHA-256 指纹（前 8 字节，与 Android 端一致），
更换 Key 后旧 Token 自动失效。非 macOS 环境提供 0600 权限的本地文件回退（仅开发用）。
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from health.core.atomic import write_text_atomic
from health.core.constants import KEYCHAIN_SERVICE
from health.core.errors import HealthError


class CredentialStoreError(HealthError):
    """凭据保存失败（例如钥匙串被锁定或不可用）。"""


@dataclass(frozen=True)
class CachedToken:
    token: str
    expires_at_millis: int


class CredentialStore(Protocol):
    """凭据存储接口：仓库只依赖这组最小方法。"""

    def has_api_key(self) -> bool: ...

    def read_api_key(self) -> str | None: ...

    def save_api_key(self, api_key: str) -> None: ...

    def read_token(self, api_key: str) -> CachedToken | None: ...

    def save_token(self, api_key: str, token: CachedToken) -> None: ...

    def clear_token(self) -> None: ...

    def clear_all(self) -> None: ...


def fingerprint(api_key: str) -> str:
    """API Key 的 SHA-256 前 8 字节十六进制串。"""
    digest = hashlib.sha256(api_key.strip().encode("utf-8")).digest()
    return digest[:8].hex()


def mask_api_key(api_key: str) -> str:
    """只显示 Key 的开头与末尾，用于设置页展示；完整 Key 永不进入 UI 或日志。"""
    clean = api_key.strip()
    if len(clean) <= 12:
        return "•" * max(len(clean), 4)
    return f"{clean[:9]}…{clean[-4:]}"


class MemoryCredentialStore:
    """内存存储：单元测试与无系统钥匙串环境使用。"""

    def __init__(self) -> None:
        self._api_key: str | None = None
        self._token: str | None = None

    def has_api_key(self) -> bool:
        return self._api_key is not None

    def read_api_key(self) -> str | None:
        return self._api_key

    def save_api_key(self, api_key: str) -> None:
        self._api_key = api_key.strip()
        self._token = None

    def read_token(self, api_key: str) -> CachedToken | None:
        if self._token is None:
            return None
        parts = self._token.split("\n")
        if len(parts) != 3 or parts[0] != fingerprint(api_key):
            return None
        try:
            expires_at = int(parts[2])
        except ValueError:
            return None
        return CachedToken(token=parts[1], expires_at_millis=expires_at)

    def save_token(self, api_key: str, token: CachedToken) -> None:
        self._token = f"{fingerprint(api_key)}\n{token.token}\n{token.expires_at_millis}"

    def clear_token(self) -> None:
        self._token = None

    def clear_all(self) -> None:
        self._api_key = None
        self._token = None


#: ``runner(args) -> (returncode, stdout, stderr)``，测试可注入假实现。
SecurityRunner = Callable[[Sequence[str]], tuple[int, str, str]]


def _run_security(args: Sequence[str]) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["/usr/bin/security", *args],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return completed.returncode, completed.stdout, completed.stderr


class KeychainCredentialStore:
    """macOS 钥匙串存储：API Key 与 Token 各占一个通用密码项。"""

    def __init__(
        self,
        service: str = KEYCHAIN_SERVICE,
        account: str = "garmin",
        *,
        runner: SecurityRunner | None = None,
    ) -> None:
        self.service = service
        self.account = account
        self._runner: SecurityRunner = runner or _run_security

    @property
    def _key_account(self) -> str:
        return f"{self.account}.api-key"

    @property
    def _token_account(self) -> str:
        return f"{self.account}.token"

    def _read_item(self, account: str) -> str | None:
        code, stdout, _stderr = self._runner(
            ["find-generic-password", "-a", account, "-s", self.service, "-w"]
        )
        if code != 0:
            return None
        return stdout[:-1] if stdout.endswith("\n") else stdout

    def _write_item(self, account: str, label: str, secret: str) -> None:
        code, _stdout, stderr = self._runner(
            [
                "add-generic-password",
                "-U",
                "-a",
                account,
                "-s",
                self.service,
                "-l",
                label,
                "-w",
                secret,
            ]
        )
        if code != 0:
            raise CredentialStoreError(
                "无法保存到 macOS 钥匙串，请确认钥匙串已解锁后重试。"
            ) from None

    def _delete_item(self, account: str) -> None:
        self._runner(["delete-generic-password", "-a", account, "-s", self.service])

    def has_api_key(self) -> bool:
        return self.read_api_key() is not None

    def read_api_key(self) -> str | None:
        raw = self._read_item(self._key_account)
        if raw is None:
            return None
        value = raw.strip()
        return value or None

    def save_api_key(self, api_key: str) -> None:
        self._write_item(self._key_account, "Health · Garmin API Key", api_key.strip())
        self._delete_item(self._token_account)

    def read_token(self, api_key: str) -> CachedToken | None:
        raw = self._read_item(self._token_account)
        if raw is None:
            return None
        # 用可打印的分隔符而不是换行：带换行的密码会被 security 以十六进制回显。
        parts = raw.split("|")
        if len(parts) != 3 or parts[0] != fingerprint(api_key):
            return None
        try:
            expires_at = int(parts[2])
        except ValueError:
            return None
        if not parts[1]:
            return None
        return CachedToken(token=parts[1], expires_at_millis=expires_at)

    def save_token(self, api_key: str, token: CachedToken) -> None:
        payload = f"{fingerprint(api_key)}|{token.token}|{token.expires_at_millis}"
        self._write_item(self._token_account, "Health · Garmin 访问令牌", payload)

    def clear_token(self) -> None:
        self._delete_item(self._token_account)

    def clear_all(self) -> None:
        self._delete_item(self._key_account)
        self._delete_item(self._token_account)


class FileCredentialStore:
    """非 macOS 的开发回退：0600 权限 JSON 文件（不用于 macOS 发行版）。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, Any]) -> None:
        write_text_atomic(self.path, json.dumps(data, ensure_ascii=False))
        with contextlib.suppress(OSError):
            os.chmod(self.path, 0o600)

    def has_api_key(self) -> bool:
        return bool(self._load().get("apiKey"))

    def read_api_key(self) -> str | None:
        value = self._load().get("apiKey")
        return value if isinstance(value, str) and value else None

    def save_api_key(self, api_key: str) -> None:
        data = self._load()
        data["apiKey"] = api_key.strip()
        data.pop("token", None)
        self._save(data)

    def read_token(self, api_key: str) -> CachedToken | None:
        token = self._load().get("token")
        if not isinstance(token, dict) or token.get("fingerprint") != fingerprint(api_key):
            return None
        value = token.get("value")
        expires = token.get("expiresAtMillis")
        if not isinstance(value, str) or not isinstance(expires, int):
            return None
        return CachedToken(token=value, expires_at_millis=expires)

    def save_token(self, api_key: str, token: CachedToken) -> None:
        data = self._load()
        data["token"] = {
            "fingerprint": fingerprint(api_key),
            "value": token.token,
            "expiresAtMillis": token.expires_at_millis,
        }
        self._save(data)

    def clear_token(self) -> None:
        data = self._load()
        data.pop("token", None)
        self._save(data)

    def clear_all(self) -> None:
        with contextlib.suppress(OSError):
            self.path.unlink(missing_ok=True)


def default_credential_store(state_dir: Path) -> CredentialStore:
    """macOS 用系统钥匙串；其他平台退回 0600 文件存储（方便开发与测试）。"""
    if sys.platform == "darwin" and Path("/usr/bin/security").is_file():
        return KeychainCredentialStore()
    return FileCredentialStore(Path(state_dir) / "credentials.json")


__all__ = [
    "CachedToken",
    "CredentialStore",
    "CredentialStoreError",
    "FileCredentialStore",
    "KeychainCredentialStore",
    "MemoryCredentialStore",
    "default_credential_store",
    "fingerprint",
    "mask_api_key",
]
