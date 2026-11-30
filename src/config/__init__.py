"""설정 패키지(src.config)의 최상위 공개 진입점(Slim Facade)을 재노출한다."""

from src.config.config import load_config
from src.config.schemas import (
    ALLOWED_DOMAINS,
    BaseConfig,
    ConfigManager,
    FeatureConfig,
    GlobalConfig,
    PipelineConfig,
)
from src.config.secrets import (
    BaseSecretSettings,
    ECOSSettings,
    FREDSettings,
    KISSettings,
    PostgresSettings,
    S3Settings,
    UPBITSettings,
)

__all__ = [
    "ALLOWED_DOMAINS",
    "BaseConfig",
    "BaseSecretSettings",
    "ConfigManager",
    "ECOSSettings",
    "FREDSettings",
    "FeatureConfig",
    "GlobalConfig",
    "KISSettings",
    "PipelineConfig",
    "PostgresSettings",
    "S3Settings",
    "UPBITSettings",
    "load_config",
]
