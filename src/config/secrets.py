"""외부 데이터 프로바이더의 민감 정보(.env / OS 환경변수) 전용 설정 모델을 정의한다."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# ==============================================================================
# Constants & Configuration
# ==============================================================================
ENV_SETTINGS_CONFIG = SettingsConfigDict(  # 모든 프로바이더 시크릿 모델이 공유하는 .env 로딩·불변·공백정리 정책
    env_file=".env",
    env_file_encoding="utf-8",
    extra="ignore",
    frozen=True,
    str_strip_whitespace=True,
)


# ==============================================================================
# Public API Classes
# ==============================================================================
class KISSettings(BaseSettings):
    """한국투자증권(KIS) API 전용 인증 및 연결 설정 모델.

    Attributes:
        app_key (SecretStr): KIS API 앱 키 (KIS_APP_KEY).
        app_secret (SecretStr): KIS API 앱 시크릿 (KIS_APP_SECRET).
        base_url (str): KIS API 기본 엔드포인트 URL (KIS_BASE_URL).
    """

    app_key: SecretStr = Field(alias="KIS_APP_KEY", min_length=1)
    app_secret: SecretStr = Field(alias="KIS_APP_SECRET", min_length=1)
    base_url: str = Field(alias="KIS_BASE_URL", min_length=1)

    model_config = ENV_SETTINGS_CONFIG


class FREDSettings(BaseSettings):
    """FRED(Federal Reserve Economic Data) API 전용 인증 및 연결 설정 모델.

    Attributes:
        api_key (SecretStr): FRED API 키 (FRED_API_KEY).
        base_url (str): FRED API 기본 엔드포인트 URL (FRED_BASE_URL).
    """

    api_key: SecretStr = Field(alias="FRED_API_KEY", min_length=1)
    base_url: str = Field(alias="FRED_BASE_URL", min_length=1)

    model_config = ENV_SETTINGS_CONFIG


class ECOSSettings(BaseSettings):
    """한국은행 경제통계시스템(ECOS) API 전용 인증 및 연결 설정 모델.

    Attributes:
        api_key (SecretStr): ECOS API 키 (ECOS_API_KEY).
        base_url (str): ECOS API 기본 엔드포인트 URL (ECOS_BASE_URL).
    """

    api_key: SecretStr = Field(alias="ECOS_API_KEY", min_length=1)
    base_url: str = Field(alias="ECOS_BASE_URL", min_length=1)

    model_config = ENV_SETTINGS_CONFIG


class UPBITSettings(BaseSettings):
    """업비트(UPBIT) API 전용 인증 및 연결 설정 모델.

    Attributes:
        api_key (SecretStr): UPBIT API 액세스 키 (UPBIT_API_KEY).
        secret_key (SecretStr): UPBIT API 시크릿 키 (UPBIT_SECRET_KEY).
        base_url (str): UPBIT API 기본 엔드포인트 URL (UPBIT_BASE_URL).
    """

    api_key: SecretStr = Field(alias="UPBIT_API_KEY", min_length=1)
    secret_key: SecretStr = Field(alias="UPBIT_SECRET_KEY", min_length=1)
    base_url: str = Field(alias="UPBIT_BASE_URL", min_length=1)

    model_config = ENV_SETTINGS_CONFIG
