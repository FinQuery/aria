"""src.config.secrets 모듈(BaseSecretSettings 및 6종 시크릿 모델)의 격리·보안 단위 테스트."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from src.config import (
    BaseSecretSettings,
    ECOSSettings,
    FREDSettings,
    KISSettings,
    PostgresSettings,
    S3Settings,
    UPBITSettings,
)
from src.exceptions import ConfigErrorCode, ConfigurationError

# ==============================================================================
# Fixtures — 호스트 OS 환경변수(대소문자 무관) 및 실제 .env 파일 완전 격리
# ==============================================================================
SECRET_ENV_KEYS_UPPER: frozenset[str] = frozenset(
    {
        "KIS_APP_KEY",
        "KIS_APP_SECRET",
        "KIS_BASE_URL",
        "FRED_API_KEY",
        "FRED_BASE_URL",
        "ECOS_API_KEY",
        "ECOS_BASE_URL",
        "UPBIT_API_KEY",
        "UPBIT_SECRET_KEY",
        "UPBIT_BASE_URL",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "S3_ENDPOINT_URL",
        "LOCAL_S3_ENDPOINT",
    }
)

ALL_SECRET_CLASSES = (
    BaseSecretSettings,
    KISSettings,
    FREDSettings,
    ECOSSettings,
    UPBITSettings,
    PostgresSettings,
    S3Settings,
)


@pytest.fixture(autouse=True)
def _clean_secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """대소문자 변형 환경변수와 실제 프로젝트 .env 기본 경로를 모두 차단해 완전 격리한다."""
    for existing_key in list(os.environ.keys()):
        if existing_key.upper() in SECRET_ENV_KEYS_UPPER:
            monkeypatch.delenv(existing_key, raising=False)
    for settings_cls in ALL_SECRET_CLASSES:
        monkeypatch.setitem(settings_cls.model_config, "env_file", None)


# ==============================================================================
# 1. 소스 우선순위(init > OS env > .env) 및 명시적 Alias 전용 조회 격리
# ==============================================================================
def test_source_precedence_init_over_env_over_multi_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange)
    env_base = tmp_path / "base.env"
    env_override = tmp_path / "override.env"
    env_base.write_text(
        "FRED_API_KEY=base_key\nFRED_BASE_URL=https://base.example.com\nUNRELATED_VAR=ignored\n",
        encoding="utf-8",
    )
    env_override.write_text("FRED_API_KEY=override_key\n", encoding="utf-8")

    # 실행 (Act)
    from_dotenv = FREDSettings(_env_file=(env_base, env_override))

    monkeypatch.setenv("FRED_API_KEY", "   ")
    monkeypatch.setenv("FRED_BASE_URL", "https://env.example.com")
    from_env_and_fallback = FREDSettings(_env_file=(env_base, env_override))

    from_init = FREDSettings(_env_file=(env_base, env_override), FRED_API_KEY="init_key")

    # 검증 (Assert)
    assert from_dotenv.api_key.get_secret_value() == "override_key"
    assert from_dotenv.base_url == "https://base.example.com"
    assert from_env_and_fallback.api_key.get_secret_value() == "override_key"
    assert from_env_and_fallback.base_url == "https://env.example.com"
    assert from_init.api_key.get_secret_value() == "init_key"
    assert from_init.base_url == "https://env.example.com"


def test_alias_only_isolation_blocks_os_user_collision_and_supports_casefold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange) — macOS/Linux의 $USER 등 파이썬 필드명과 동일한 OS 환경변수 주입
    monkeypatch.setenv("USER", "os_host_user")
    monkeypatch.setenv("HOST", "os_host_name")
    monkeypatch.setenv("POSTGRES_HOST", "db.local")
    monkeypatch.setenv("POSTGRES_DB", "aria")
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw-123")

    # 실행 (Act)
    with pytest.raises(ConfigurationError) as exc_info:
        PostgresSettings()

    monkeypatch.setenv("postgres_user", "aria_user")
    cfg = PostgresSettings()

    # 검증 (Assert)
    assert exc_info.value.error_code == ConfigErrorCode.SECRET_VALIDATION
    assert "POSTGRES_USER" in exc_info.value.details["failed_fields"]
    assert cfg.user == "aria_user"
    assert cfg.port == 5432


def test_all_four_provider_settings_bind_explicit_env_aliases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange)
    env_values = {
        "KIS_APP_KEY": "kis-ak",
        "KIS_APP_SECRET": "kis-as",
        "KIS_BASE_URL": "https://openapi.koreainvestment.com:9443",
        "FRED_API_KEY": "fred-k",
        "FRED_BASE_URL": "https://api.stlouisfed.org/fred",
        "ECOS_API_KEY": "ecos-k",
        "ECOS_BASE_URL": "https://ecos.bok.or.kr/api",
        "UPBIT_API_KEY": "upbit-k",
        "UPBIT_SECRET_KEY": "upbit-s",
        "UPBIT_BASE_URL": "https://api.upbit.com",
    }
    for key, val in env_values.items():
        monkeypatch.setenv(key, val)

    # 실행 (Act)
    kis = KISSettings()
    fred = FREDSettings()
    ecos = ECOSSettings()
    upbit = UPBITSettings()

    # 검증 (Assert)
    assert kis.app_key.get_secret_value() == "kis-ak"
    assert kis.app_secret.get_secret_value() == "kis-as"
    assert fred.api_key.get_secret_value() == "fred-k"
    assert ecos.api_key.get_secret_value() == "ecos-k"
    assert upbit.api_key.get_secret_value() == "upbit-k"
    assert upbit.secret_key.get_secret_value() == "upbit-s"


def test_secret_str_whitespace_stripping_masking_and_immutability() -> None:
    # 준비 (Arrange)
    padded_secret = SecretStr("  ecos-secret-token  ")
    padded_url = "  https://ecos.bok.or.kr/api  "

    # 실행 (Act)
    cfg = ECOSSettings(api_key=padded_secret, base_url=padded_url)
    with pytest.raises(ConfigurationError) as exc_blank:
        ECOSSettings(api_key=SecretStr("   "), base_url="https://ecos.bok.or.kr")
    with pytest.raises(ValidationError) as exc_frozen:
        cfg.base_url = "https://other.example.com"  # type: ignore[misc]

    # 검증 (Assert)
    assert cfg.api_key.get_secret_value() == "ecos-secret-token"
    assert cfg.base_url == "https://ecos.bok.or.kr/api"
    assert "ecos-secret-token" not in str(cfg.api_key)
    assert "ecos-secret-token" not in repr(cfg)
    assert exc_blank.value.error_code == ConfigErrorCode.SECRET_VALIDATION
    assert exc_frozen.value.error_count() >= 1


# ==============================================================================
# 2. 4개 검증 진입점의 평문 시크릿 비노출 보안 계약
# ==============================================================================
def test_validation_errors_never_leak_plaintext_secrets_across_all_entrypoints() -> None:
    # 준비 (Arrange)
    secret_token = "SUPER_SECRET_DO_NOT_LEAK_999"
    bad_url = "ftp://leaked-host.internal/token-xyz"
    payload = {
        "KIS_APP_KEY": secret_token,
        "KIS_APP_SECRET": secret_token,
        "KIS_BASE_URL": bad_url,
    }
    entrypoints = (
        lambda: KISSettings(**payload),
        lambda: KISSettings.model_validate(payload),
        lambda: KISSettings.model_validate_json(json.dumps(payload)),
        lambda: KISSettings.model_validate_strings(payload),
        lambda: KISSettings.model_validate(secret_token),
        lambda: KISSettings.model_validate_json(f'{{"KIS_APP_KEY": "{secret_token}"'),
        lambda: KISSettings.model_validate_strings(secret_token),
    )

    # 실행 (Act)
    captured_errors: list[ConfigurationError] = []
    for invoke in entrypoints:
        with pytest.raises(ConfigurationError) as exc_info:
            invoke()
        captured_errors.append(exc_info.value)

    # 검증 (Assert)
    for err in captured_errors:
        serialized = json.dumps(err.to_dict(), ensure_ascii=False)
        assert err.error_code == ConfigErrorCode.SECRET_VALIDATION
        assert err.should_retry is False
        assert err.__cause__ is None
        assert err.original_exception is None
        assert err.details["model"] == "KISSettings"
        assert err.details["error_count"] >= 1
        assert secret_token not in str(err)
        assert secret_token not in serialized
        assert bad_url not in str(err)
        assert bad_url not in serialized


# ==============================================================================
# 3. Provider URL · Postgres 포트 · S3 자격증명 쌍 & Endpoint 폴백 계약
# ==============================================================================
@pytest.mark.parametrize("bad_url", ["ftp://api.upbit.com", "https://"])
def test_provider_settings_reject_invalid_scheme_and_missing_host(bad_url: str) -> None:
    # 준비 (Arrange) — parametrize 비정상 스킴·호스트 누락 URL 사용
    # 실행 (Act)
    with pytest.raises(ConfigurationError) as exc_info:
        UPBITSettings(
            UPBIT_API_KEY="access",
            UPBIT_SECRET_KEY="secret",
            UPBIT_BASE_URL=bad_url,
        )

    # 검증 (Assert)
    assert exc_info.value.error_code == ConfigErrorCode.SECRET_VALIDATION


def test_postgres_port_boundaries() -> None:
    # 준비 (Arrange)
    base: dict[str, Any] = {
        "POSTGRES_HOST": "localhost",
        "POSTGRES_DB": "aria",
        "POSTGRES_USER": "aria",
        "POSTGRES_PASSWORD": "pw",
    }

    # 실행 (Act)
    min_port_cfg = PostgresSettings(POSTGRES_PORT=1, **base)
    max_port_cfg = PostgresSettings(POSTGRES_PORT=65535, **base)
    with pytest.raises(ConfigurationError) as exc_zero:
        PostgresSettings(POSTGRES_PORT=0, **base)
    with pytest.raises(ConfigurationError) as exc_over:
        PostgresSettings(POSTGRES_PORT=65536, **base)

    # 검증 (Assert)
    assert min_port_cfg.port == 1
    assert max_port_cfg.port == 65535
    assert exc_zero.value.error_code == ConfigErrorCode.SECRET_VALIDATION
    assert exc_over.value.error_code == ConfigErrorCode.SECRET_VALIDATION


def test_s3_settings_iam_role_mode_and_blank_normalization() -> None:
    # 준비 (Arrange)
    blank_secret = SecretStr("   ")

    # 실행 (Act)
    iam_role_cfg = S3Settings()
    blank_normalized = S3Settings(
        AWS_ACCESS_KEY_ID="   ",
        AWS_SECRET_ACCESS_KEY=blank_secret,
        S3_ENDPOINT_URL="   ",
    )
    with_keys = S3Settings(
        AWS_ACCESS_KEY_ID="ak",
        AWS_SECRET_ACCESS_KEY="sk",
        S3_ENDPOINT_URL="http://localhost:9000",
    )

    # 검증 (Assert)
    assert iam_role_cfg.access_key_id is None
    assert iam_role_cfg.secret_access_key is None
    assert iam_role_cfg.endpoint_url is None
    assert blank_normalized.access_key_id is None
    assert blank_normalized.secret_access_key is None
    assert blank_normalized.endpoint_url is None
    assert with_keys.model_dump(by_alias=True)["S3_ENDPOINT_URL"] == "http://localhost:9000"


def test_s3_settings_model_validator_rejects_half_credentials_and_bad_endpoint_without_leaking() -> None:
    # 준비 (Arrange)
    secret_ak = "AKIA_SECRET_KEY_LEAK_CHECK"
    bad_endpoint = "s3://private-bucket-leak-check"

    # 실행 (Act)
    with pytest.raises(ConfigurationError) as exc_half_ak:
        S3Settings(AWS_ACCESS_KEY_ID=secret_ak)
    with pytest.raises(ConfigurationError) as exc_half_sk:
        S3Settings(AWS_SECRET_ACCESS_KEY=secret_ak)
    with pytest.raises(ConfigurationError) as exc_bad_ep:
        S3Settings(S3_ENDPOINT_URL=bad_endpoint)

    # 검증 (Assert) — 모델 레벨 오류(loc=())에서도 평문 비노출·원인 미체이닝 계약 준수
    for err in (exc_half_ak.value, exc_half_sk.value, exc_bad_ep.value):
        serialized = json.dumps(err.to_dict(), ensure_ascii=False)
        assert err.error_code == ConfigErrorCode.SECRET_VALIDATION
        assert err.details["failed_fields"] == []
        assert err.__cause__ is None
        assert err.original_exception is None
        assert secret_ak not in str(err) and secret_ak not in serialized
        assert bad_endpoint not in str(err) and bad_endpoint not in serialized


def test_s3_endpoint_alias_choices_and_blank_shadowing_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange)
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("LOCAL_S3_ENDPOINT=http://dotenv-minio:9000\n", encoding="utf-8")

    # 실행 (Act)
    monkeypatch.setenv("S3_ENDPOINT_URL", "   ")
    from_env_fallback = S3Settings(_env_file=dotenv_path)

    monkeypatch.setenv("S3_ENDPOINT_URL", "https://s3.custom.local")
    monkeypatch.setenv("LOCAL_S3_ENDPOINT", "http://localhost:9000")
    primary_wins = S3Settings()

    via_init = S3Settings(S3_ENDPOINT_URL="   ", LOCAL_S3_ENDPOINT="http://init-minio:9000")
    via_validate = S3Settings.model_validate(
        {"S3_ENDPOINT_URL": "   ", "LOCAL_S3_ENDPOINT": "http://validate-minio:9000"}
    )

    # 검증 (Assert)
    assert from_env_fallback.endpoint_url == "http://dotenv-minio:9000"
    assert primary_wins.endpoint_url == "https://s3.custom.local"
    assert via_init.endpoint_url == "http://init-minio:9000"
    assert via_validate.endpoint_url == "http://validate-minio:9000"
