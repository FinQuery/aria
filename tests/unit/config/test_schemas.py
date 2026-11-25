"""설정 스키마 모델(BaseConfig, GlobalConfig, ConfigManager) 단위 테스트."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from src.config import (
    ALLOWED_DOMAINS,
    BaseConfig,
    ConfigManager,
    GlobalConfig,
    KISSettings,
    LoggingConfig,
    PathsConfig,
    PostgresStorageConfig,
    S3StorageConfig,
    load_config,
)
from src.config.schemas import ConfigManager as SchemaConfigManager


# ==============================================================================
# Public API Smoke Test
# ==============================================================================
def test_public_api_imports_smoke() -> None:
    """src.config 최상위 패키지에서 핵심 공개 API가 정상 노출되는지 확인한다."""
    # Arrange / Act / Assert: 주요 공개 진입점 심볼 및 허용 도메인 계약 확인
    assert callable(load_config)
    assert ConfigManager is SchemaConfigManager
    assert issubclass(ConfigManager, BaseConfig)
    assert ALLOWED_DOMAINS == ("pipeline", "feature", "dataset", "model")
    assert hasattr(KISSettings, "model_validate")


# ==============================================================================
# BaseConfig Tests
# ==============================================================================
def test_base_config_enforces_frozen_and_extra_forbid() -> None:
    """BaseConfig의 정상 바인딩, 불변성(frozen), 미정의 키 차단(extra='forbid')을 검증한다."""
    # Arrange: BaseConfig를 상속한 최소 하위 스키마 정의
    class SampleConfig(BaseConfig):
        name: str
        count: int = 1

    # Act: 정상 인스턴스 생성
    instance = SampleConfig(name="alpha")

    # Assert: 필드 바인딩, 속성 재할당 차단, 미정의 키 차단 확인
    assert instance.name == "alpha"
    assert instance.count == 1
    with pytest.raises(ValidationError):
        instance.name = "beta"
    with pytest.raises(ValidationError):
        SampleConfig(name="alpha", undefined_key=True)


# ==============================================================================
# GlobalConfig & Storage Schema Tests
# ==============================================================================
def test_global_config_defaults_and_storage_discriminator() -> None:
    """GlobalConfig 기본값, Discriminated Union 자동 분기, 비정상 타입/로그 레벨 차단을 검증한다."""
    # Arrange: S3와 PostgreSQL 프로필이 혼재된 원시 설정 딕셔너리 준비
    raw_global = {
        "storage": {
            "lake": {
                "type": "s3",
                "region": "ap-northeast-2",
                "bucket_name": "aria-bucket",
                "prefix": "bronze/",
                "partition_cols": ["dt"],
                "tuning": {"multipart_threshold": 8388608},
            },
            "dw": {
                "type": "postgres",
                "host": "localhost",
                "port": 5432,
                "database": "aria",
                "user": "postgres",
                "default_schema": "public",
                "pool": {"min_size": 1, "max_size": 5},
            },
        }
    }

    # Act: 기본 인스턴스 및 스토리지 포함 인스턴스 검증 생성
    default_cfg = GlobalConfig()
    cfg = GlobalConfig.model_validate(raw_global)

    # Assert: 기본값·다형성 분기 정상 동작 및 미지원 type·잘못된 로그 레벨 거부 확인
    assert default_cfg.paths == PathsConfig(
        data_root=Path("data"),
        artifact_root=Path("artifacts"),
        log_dir=Path("logs"),
    )
    assert default_cfg.logging == LoggingConfig(level="INFO", filename="app.log")
    assert default_cfg.seed == 42
    assert default_cfg.storage == {}

    assert isinstance(cfg.storage["lake"], S3StorageConfig)
    assert cfg.storage["lake"].partition_cols == ["dt"]
    assert isinstance(cfg.storage["dw"], PostgresStorageConfig)
    assert cfg.storage["dw"].pool == {"min_size": 1, "max_size": 5}

    with pytest.raises(ValidationError):
        GlobalConfig.model_validate({"storage": {"bad": {"type": "gcs", "bucket_name": "b"}}})
    with pytest.raises(ValidationError):
        LoggingConfig(level="TRACE")


@pytest.mark.parametrize("port", [1, 65535])
def test_postgres_storage_port_valid_boundaries(port: int) -> None:
    """PostgresStorageConfig 포트 하한(1)과 상한(65535) 경계값 허용을 검증한다."""
    # Arrange / Act: 경계 포트로 모델 생성
    pg = PostgresStorageConfig(
        host="127.0.0.1",
        port=port,
        database="finquery",
        user="reader",
        default_schema="raw",
    )

    # Assert: 포트 바인딩 및 기본 pool 빈 딕셔너리 확인
    assert pg.port == port
    assert pg.pool == {}


@pytest.mark.parametrize("invalid_port", [0, 65536])
def test_postgres_storage_port_out_of_bounds_raises(invalid_port: int) -> None:
    """PostgresStorageConfig 포트 허용 범위 이탈 경계값(0, 65536) 차단을 검증한다."""
    # Arrange / Act / Assert: 범위 이탈 포트 입력 시 ValidationError 발생 확인
    with pytest.raises(ValidationError):
        PostgresStorageConfig(
            host="127.0.0.1",
            port=invalid_port,
            database="finquery",
            user="reader",
            default_schema="raw",
        )


# ==============================================================================
# ConfigManager Root Schema Tests
# ==============================================================================
def test_config_manager_alias_domains_and_strict_validation() -> None:
    """ConfigManager의 alias('global') 매핑, 도메인 슬롯 기본값, 필수 키 누락·미정의 키 차단을 검증한다."""
    # Arrange / Act: YAML 별칭('global') 기반 최소 구성과 필드명(populate_by_name) 기반 전체 구성 생성
    minimal = ConfigManager.model_validate({"env": "dev", "global": {}})
    full = ConfigManager(
        env="prod",
        global_config=GlobalConfig(seed=7),
        pipeline={"batch_size": 100},
        model={"lr": 0.001},
    )

    # Assert: 정상 바인딩 및 필수 키 누락·비허용 최상위 키 차단 확인
    assert minimal.env == "dev"
    assert isinstance(minimal.global_config, GlobalConfig)
    assert (minimal.pipeline, minimal.feature, minimal.dataset, minimal.model) == (
        None,
        None,
        None,
        None,
    )
    assert full.global_config.seed == 7
    assert full.pipeline == {"batch_size": 100}
    assert full.model == {"lr": 0.001}

    with pytest.raises(ValidationError):
        ConfigManager.model_validate({"global": {}})
    with pytest.raises(ValidationError):
        ConfigManager.model_validate({"env": "dev"})
    with pytest.raises(ValidationError):
        ConfigManager.model_validate({"env": "dev", "global": {}, "unknown_domain": {}})
