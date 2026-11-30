"""실제 configs/*.yaml · src.config(로더·스키마) · src.exceptions의 통합 로딩 및 예외 전파 테스트."""

import json

import pytest
from pydantic import ValidationError

from src.config import load_config
from src.config.schemas import (
    BronzeWorkflowConfig,
    GoldWorkflowConfig,
    PostgresBackendConfig,
    S3BackendConfig,
    SilverWorkflowConfig,
)
from src.exceptions import AriaError, ConfigErrorCode, ConfigurationError


@pytest.fixture(autouse=True)
def _isolate_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """호스트 환경변수 APP_ENV / APP_CONFIG_DIR이 실제 configs/ 통합 검증에 누출되지 않도록 격리한다."""
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("APP_CONFIG_DIR", raising=False)


# ==============================================================================
# 1. 실제 configs/*.yaml 정상 로딩 및 교차 결합 흐름
# ==============================================================================
def test_load_dev_and_prod_configs_with_storage_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange)
    target_layers = ("bronze", "silver", "gold")

    # 실행 (Act) — APP_ENV 기반 실제 configs/*.yaml(구버전 루트 *.yml 공존) 로드
    monkeypatch.setenv("APP_ENV", "dev")
    dev_cfg = load_config()
    monkeypatch.setenv("APP_ENV", "prod")
    prod_cfg = load_config()

    # 검증 (Assert) — 활성/미구축 슬롯, dev/prod 물리 격리, global.seed 자동 상속
    assert dev_cfg.env == "dev"
    assert prod_cfg.env == "prod"
    assert dev_cfg.pipeline is not None and dev_cfg.feature is not None
    assert dev_cfg.dataset is None and dev_cfg.model is None
    assert prod_cfg.pipeline is not None and prod_cfg.feature is not None

    dev_s3 = dev_cfg.global_config.storage.backends["s3"]
    dev_pg = dev_cfg.global_config.storage.backends["postgres"]
    prod_pg = prod_cfg.global_config.storage.backends["postgres"]
    assert isinstance(dev_s3, S3BackendConfig)
    assert isinstance(dev_pg, PostgresBackendConfig)
    assert isinstance(prod_pg, PostgresBackendConfig)
    assert dev_cfg.global_config.logging.level == "DEBUG"
    assert prod_cfg.global_config.logging.level == "INFO"
    assert dev_pg.default_schema != prod_pg.default_schema
    assert prod_pg.pool.max_size >= dev_pg.pool.max_size
    assert (
        dev_cfg.pipeline.preprocessing.outlier_diagnosis.isolation_forest.random_state
        == dev_cfg.global_config.seed
    )

    for layer in target_layers:
        dev_bucket = dev_cfg.global_config.storage.datasets[layer].bucket_name
        prod_bucket = prod_cfg.global_config.storage.datasets[layer].bucket_name
        assert "-dev-" in dev_bucket
        assert "-dev-" not in prod_bucket
        assert dev_bucket != prod_bucket


def test_load_configs_propagates_runtime_overrides_and_supports_selective_domains() -> None:
    # 준비 (Arrange)
    override_seed = 2026
    runtime_overrides = {
        "global.seed": override_seed,
        "feature.target.enabled": False,
    }

    # 실행 (Act)
    overridden_cfg = load_config(env="dev", overrides=runtime_overrides)
    global_only = load_config(env="dev", domains=[])
    pipeline_only = load_config(env="dev", domains=["pipeline"])
    feature_only = load_config(env="dev", domains=["feature"])

    # 검증 (Assert)
    assert overridden_cfg.pipeline is not None and overridden_cfg.feature is not None
    assert (
        overridden_cfg.pipeline.preprocessing.outlier_diagnosis.isolation_forest.random_state
        == override_seed
    )
    assert overridden_cfg.feature.target.enabled is False
    assert global_only.pipeline is None and global_only.feature is None
    assert pipeline_only.pipeline is not None and pipeline_only.feature is None
    assert feature_only.pipeline is None and feature_only.feature is not None


def test_load_configs_satisfies_pipeline_and_feature_domain_contracts() -> None:
    # 준비 (Arrange)
    expected_asset_classes = {"market", "macro", "equity", "commodity", "derivatives"}
    expected_feature_tasks = {
        "TrendMomentum",
        "VolatilityRisk",
        "MacroCrossAsset",
        "DerivativesVolume",
        "CalendarSeasonality",
    }

    # 실행 (Act)
    cfg = load_config(env="dev")

    # 검증 (Assert) — 5대 자산군 커버리지, 3계층 메달리온 체인, 피처 태스크 구성 확인
    assert cfg.pipeline is not None and cfg.feature is not None
    assert {src.asset_class for src in cfg.pipeline.sources.values()} == expected_asset_classes
    assert {task.task_name for task in cfg.feature.features} == expected_feature_tasks
    assert cfg.feature.target.forecast_horizon_days >= 1

    for group in ("asia", "global"):
        bronze = cfg.pipeline.workflows[f"bronze_daily_{group}"]
        silver = cfg.pipeline.workflows[f"silver_daily_{group}"]
        gold = cfg.pipeline.workflows[f"gold_daily_{group}"]
        assert isinstance(bronze, BronzeWorkflowConfig)
        assert isinstance(silver, SilverWorkflowConfig)
        assert isinstance(gold, GoldWorkflowConfig)
        assert bronze.selector.schedule_group == group
        assert silver.upstream == f"bronze_daily_{group}"
        assert gold.upstream == f"silver_daily_{group}"


# ==============================================================================
# 2. 실제 configs/*.yaml 기반 실패 및 예외·로그 전파 흐름
# ==============================================================================
def test_runtime_override_violating_real_cross_domain_invariants_propagates_configuration_error() -> None:
    # 준비 (Arrange) — 실제 preprocessing.yaml(lookback=20) 및 global.yaml(datasets)과 충돌하는 오버라이드
    short_lookback_override = {"pipeline.workflows.gold_daily_asia.lookback_trading_days": 5}
    unregistered_dataset_override = {
        "pipeline.workflows.gold_daily_asia.target_dataset": "unregistered_layer"
    }

    # 실행 (Act)
    with pytest.raises(ConfigurationError) as exc_lookback:
        load_config(env="dev", overrides=short_lookback_override)
    with pytest.raises(ConfigurationError) as exc_dataset:
        load_config(env="dev", overrides=unregistered_dataset_override)

    # 검증 (Assert) — 원시 ValidationError가 ConfigurationError·to_dict() 로깅 계약으로 일관 전파
    for err in (exc_lookback.value, exc_dataset.value):
        payload = err.to_dict()
        assert isinstance(err, AriaError)
        assert err.error_code == ConfigErrorCode.SCHEMA_VALIDATION
        assert err.should_retry is False
        assert isinstance(err.__cause__, ValidationError)
        assert list(payload.keys())[:2] == ["error_type", "message"]
        assert payload["error_code"] == "SCHEMA_VALIDATION"
        assert json.loads(json.dumps(payload, ensure_ascii=False))["error_type"] == "ConfigurationError"


def test_invalid_runtime_env_and_inactive_domain_override_propagate_structured_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 준비 (Arrange)
    monkeypatch.setenv("APP_ENV", "staging")

    # 실행 (Act) — 1) 실제 configs/env/에 없는 환경 로드  2) 미로드 도메인 오버라이드 시도
    with pytest.raises(ConfigurationError) as exc_missing_env:
        load_config()
    with pytest.raises(ConfigurationError) as exc_inactive_domain:
        load_config(env="dev", domains=["pipeline"], overrides={"feature.target.enabled": False})

    # 검증 (Assert)
    missing_payload = exc_missing_env.value.to_dict()
    inactive_payload = exc_inactive_domain.value.to_dict()
    assert exc_missing_env.value.error_code == ConfigErrorCode.FILE_NOT_FOUND
    assert exc_missing_env.value.should_retry is False
    assert isinstance(exc_missing_env.value.__cause__, FileNotFoundError)
    assert json.loads(json.dumps(missing_payload))["error_code"] == "FILE_NOT_FOUND"

    assert exc_inactive_domain.value.error_code == ConfigErrorCode.DISALLOWED_OVERRIDE_NAMESPACE
    assert exc_inactive_domain.value.should_retry is False
    assert json.loads(json.dumps(inactive_payload))["error_code"] == "DISALLOWED_OVERRIDE_NAMESPACE"
