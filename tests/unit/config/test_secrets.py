"""외부 데이터 프로바이더 시크릿 모델(src.config.secrets) 단위 테스트."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from src.config.secrets import (
    ECOSSettings,
    FREDSettings,
    KISSettings,
    UPBITSettings,
)

# ==============================================================================
# Constants & Configuration
# ==============================================================================
PROVIDER_ENV_KEYS: tuple[str, ...] = (  # 테스트 격리를 위해 초기화할 프로바이더 환경변수 목록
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
)


# ==============================================================================
# Fixtures
# ==============================================================================
@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """실제 프로젝트 .env와 OS 환경변수 영향을 차단한 격리 환경을 구성한다."""
    # 작업 디렉토리를 임시 폴더로 전환하고 기존 프로바이더 환경변수 제거
    monkeypatch.chdir(tmp_path)
    for key in PROVIDER_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    return tmp_path


# ==============================================================================
# Secret Loading, Masking & Fail-Fast Tests
# ==============================================================================
def test_provider_secrets_load_from_env_and_mask_values(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """4개 프로바이더 시크릿 모델의 환경변수 로딩과 SecretStr 마스킹 정책을 검증한다."""
    # Arrange: 4개 프로바이더 필수 환경변수 주입
    env_values = {
        "KIS_APP_KEY": "kis-secret-app-key",
        "KIS_APP_SECRET": "kis-secret-app-secret",
        "KIS_BASE_URL": "https://openapi.koreainvestment.com",
        "FRED_API_KEY": "fred-secret-api-key",
        "FRED_BASE_URL": "https://api.stlouisfed.org/fred",
        "ECOS_API_KEY": "ecos-secret-api-key",
        "ECOS_BASE_URL": "https://ecos.bok.or.kr/api",
        "UPBIT_API_KEY": "upbit-secret-api-key",
        "UPBIT_SECRET_KEY": "upbit-secret-key",
        "UPBIT_BASE_URL": "https://api.upbit.com",
    }
    for key, value in env_values.items():
        monkeypatch.setenv(key, value)

    # Act: 각 프로바이더 설정 모델 인스턴스화
    kis = KISSettings()
    fred = FREDSettings()
    ecos = ECOSSettings()
    upbit = UPBITSettings()

    # Assert: 원본 값 접근 가능 여부와 str()/repr() 평문 비노출(마스킹) 확인
    assert kis.app_key.get_secret_value() == "kis-secret-app-key"
    assert kis.app_secret.get_secret_value() == "kis-secret-app-secret"
    assert kis.base_url == "https://openapi.koreainvestment.com"
    assert "kis-secret-app-key" not in str(kis)
    assert "kis-secret-app-secret" not in repr(kis)

    assert fred.api_key.get_secret_value() == "fred-secret-api-key"
    assert "fred-secret-api-key" not in repr(fred)

    assert ecos.api_key.get_secret_value() == "ecos-secret-api-key"
    assert "ecos-secret-api-key" not in repr(ecos)

    assert upbit.api_key.get_secret_value() == "upbit-secret-api-key"
    assert upbit.secret_key.get_secret_value() == "upbit-secret-key"
    assert "upbit-secret-key" not in repr(upbit)


def test_provider_secrets_load_from_dotenv_and_ignore_extra(isolated_env: Path) -> None:
    """UTF-8 .env 파일 로딩과 무관한 키 무시(extra='ignore') 정책을 검증한다."""
    # Arrange: 무관한 키를 포함한 임시 .env 파일 작성
    (isolated_env / ".env").write_text(
        "FRED_API_KEY=dotenv-fred-key\n"
        "FRED_BASE_URL=https://fred.example.com\n"
        "UNRELATED_EXTRA_KEY=ignored\n",
        encoding="utf-8",
    )

    # Act: .env 기반 FREDSettings 로드
    fred = FREDSettings()

    # Assert: 필수 값 정상 로드 및 평문 마스킹 확인
    assert fred.api_key.get_secret_value() == "dotenv-fred-key"
    assert fred.base_url == "https://fred.example.com"
    assert "dotenv-fred-key" not in repr(fred)


@pytest.mark.parametrize(
    "settings_cls",
    [KISSettings, FREDSettings, ECOSSettings, UPBITSettings],
)
def test_provider_secrets_missing_env_raises_validation_error(
    isolated_env: Path,
    settings_cls: type[Any],
) -> None:
    """필수 환경변수 누락 시 각 프로바이더 모델이 즉시 ValidationError를 발생시키는지 검증한다."""
    # Arrange / Act / Assert: 격리 환경에서 필수 환경변수 없이 인스턴스화 시 실패 확인
    with pytest.raises(ValidationError):
        settings_cls()
