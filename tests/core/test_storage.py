"""凭据存储（假钥匙串）、快照缓存、路径与日志。"""

from __future__ import annotations

import logging
import stat
from pathlib import Path

import pytest

from health.core import paths
from health.core.data.cache import SnapshotCache, SnapshotCodec
from health.core.data.credentials import (
    CachedToken,
    CredentialStoreError,
    FileCredentialStore,
    KeychainCredentialStore,
    fingerprint,
    mask_api_key,
)
from health.core.logs import configure_logging
from tests.helpers import make_snapshot


class FakeKeychain:
    """模拟 /usr/bin/security 的通用密码项命令。"""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.fail_add = False
        self.commands: list[list[str]] = []

    def __call__(self, args):
        args = list(args)
        self.commands.append(args)
        command = args[0]
        account = args[args.index("-a") + 1]
        service = args[args.index("-s") + 1]
        key = (service, account)
        if command == "add-generic-password":
            if self.fail_add:
                return 1, "", "keychain locked"
            self.items[key] = args[args.index("-w") + 1]
            return 0, "", ""
        if command == "find-generic-password":
            if key not in self.items:
                return 44, "", "not found"
            return 0, self.items[key] + "\n", ""
        if command == "delete-generic-password":
            if key not in self.items:
                return 44, "", "not found"
            del self.items[key]
            return 0, "", ""
        return 1, "", "unknown"


def test_keychain_round_trip_and_fingerprint_binding() -> None:
    fake = FakeKeychain()
    store = KeychainCredentialStore(service="test.health", runner=fake)
    assert store.has_api_key() is False
    assert store.read_api_key() is None
    assert store.read_token("key") is None

    store.save_api_key("  GCDC_secret  ")
    assert store.has_api_key() is True
    assert store.read_api_key() == "GCDC_secret"
    assert fake.items[("test.health", "garmin.api-key")] == "GCDC_secret"

    token = CachedToken(token="jwt-token-value", expires_at_millis=1_797_250_000_000)
    store.save_token("GCDC_secret", token)
    assert store.read_token("GCDC_secret") == token
    # 更换 Key 后旧 Token 指纹不匹配，自动失效。
    assert store.read_token("GCDC_other") is None
    stored_payload = fake.items[("test.health", "garmin.token")]
    assert stored_payload.split("|")[0] == fingerprint("GCDC_secret")

    store.clear_token()
    assert store.read_token("GCDC_secret") is None

    store.save_token("GCDC_secret", token)
    store.save_api_key("GCDC_new")
    assert store.read_api_key() == "GCDC_new"
    assert store.read_token("GCDC_secret") is None  # 保存新 Key 时顺带清掉旧 Token

    store.save_token("GCDC_new", token)
    store.clear_all()
    assert store.has_api_key() is False
    assert store.read_token("GCDC_new") is None


def test_keychain_save_failure_raises_user_facing_error() -> None:
    fake = FakeKeychain()
    store = KeychainCredentialStore(service="test.health", runner=fake)
    fake.fail_add = True
    with pytest.raises(CredentialStoreError) as error:
        store.save_api_key("GCDC_secret")
    assert "钥匙串" in str(error.value)
    with pytest.raises(CredentialStoreError):
        store.save_token("GCDC_secret", CachedToken("t", 1))
    # 读取失败不抛异常。
    assert store.read_api_key() is None
    assert store.read_token("GCDC_secret") is None
    store.clear_all()


def test_keychain_handles_malformed_token_payload() -> None:
    fake = FakeKeychain()
    store = KeychainCredentialStore(service="test.health", runner=fake)
    store.save_api_key("GCDC_secret")
    fake.items[("test.health", "garmin.token")] = "garbage"
    assert store.read_token("GCDC_secret") is None
    fake.items[("test.health", "garmin.token")] = f"{fingerprint('GCDC_secret')}|value|not-a-number"
    assert store.read_token("GCDC_secret") is None
    fake.items[("test.health", "garmin.token")] = f"{fingerprint('GCDC_secret')}||123"
    assert store.read_token("GCDC_secret") is None


def test_file_credential_store_fallback(tmp_path: Path) -> None:
    path = tmp_path / "credentials.json"
    store = FileCredentialStore(path)
    assert store.has_api_key() is False
    store.save_api_key("GCDC_file_key")
    assert store.read_api_key() == "GCDC_file_key"
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        pytest.fail("凭据文件权限应为 0600")
    token = CachedToken("jwt", 123456789)
    store.save_token("GCDC_file_key", token)
    assert store.read_token("GCDC_file_key") == token
    assert store.read_token("another") is None
    store.clear_token()
    assert store.read_token("GCDC_file_key") is None
    store.save_api_key("GCDC_again")
    # 损坏文件按未连接处理。
    path.write_text("{broken", encoding="utf-8")
    assert store.has_api_key() is False
    store.clear_all()


def test_mask_api_key_hides_short_values_entirely() -> None:
    assert mask_api_key("short") == "•••••"
    assert mask_api_key("  GCDC_1234-5678-90ab  ") == "GCDC_1234…90ab"


def test_snapshot_cache_round_trip_and_errors(tmp_path: Path) -> None:
    cache = SnapshotCache(tmp_path / "state" / "health_snapshot.json")
    assert cache.read() is None
    snapshot = make_snapshot(enrich=False)
    cache.write(snapshot)
    assert cache.read() == snapshot
    # 覆盖写入后目录里不留临时文件。
    cache.write(snapshot)
    leftovers = list(cache.path.parent.glob("*.tmp"))
    assert leftovers == []
    # 损坏文件读取返回 None，不抛异常。
    cache.path.write_text("{bad json", encoding="utf-8")
    assert cache.read() is None
    cache.clear()
    assert cache.path.exists() is False
    cache.clear()  # 重复清理不抛异常
    # 无效 JSON 编码结果也被容错。
    assert SnapshotCodec.decode('{"daily":[{"date":"2026-12-14"}],"sleep":null}') is not None


def test_paths_respect_explicit_base_and_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "explicit"
    assert paths.app_state_dir(base=base) == base
    assert paths.snapshot_file(base=base) == base / "health_snapshot.json"
    assert paths.log_file(base=base) == base / "logs" / "health.log"

    override = tmp_path / "env"
    monkeypatch.setenv("HEALTH_DATA_DIR", str(override))
    assert paths.app_state_dir() == override
    assert paths.snapshot_file() == override / "health_snapshot.json"
    assert paths.app_state_dir(base=base) == base

    icons = paths.app_icon_files()
    assert icons and all(path.is_file() for path in icons)
    assert paths.app_icon_master().name == "health-icon-1024.png"


def test_configure_logging_is_idempotent_and_writes_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HEALTH_DATA_DIR", str(tmp_path))
    first = configure_logging(base=tmp_path)
    second = configure_logging(base=tmp_path)
    assert first == second == tmp_path / "logs" / "health.log"
    logging.getLogger("health.test").info("测试日志条目")
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert "测试日志条目" in (tmp_path / "logs" / "health.log").read_text(encoding="utf-8")
