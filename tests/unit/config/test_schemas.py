"""src.config.schemas 패키지(전역·피처·파이프라인·ConfigManager 교차 불변식) 단위 테스트."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from src.config.schemas import (
    BronzeWorkflowConfig,
    CalendarSeasonalityTaskConfig,
    ConfigManager,
    DatasetStorageConfig,
    FeatureConfig,
    GapThresholdsConfig,
    GlobalConfig,
    GoldWorkflowConfig,
    IOPolicyConfig,
    LoggingConfig,
    PathsConfig,
    PipelineConfig,
    PostgresBackendConfig,
    PostgresPoolConfig,
    PreprocessingConfig,
    S3BackendConfig,
    SchemaPolicyConfig,
    SilverWorkflowConfig,
    SourceCatalogConfig,
    SourceEndpointConfig,
    StorageConfig,
    TrendMomentumParamsConfig,
    TrendMomentumTaskConfig,
    VolatilityRiskParamsConfig,
    WindowPairConfig,
    WorkflowSelectorConfig,
)


# ==============================================================================
# Minimal Synthetic Payload Builders
# ==============================================================================
def _make_global_payload(seed: int = 42) -> dict[str, Any]:
    return {
        "seed": seed,
        "storage": {
            "backends": {
                "s3": {"type": "s3", "region": "ap-northeast-2"},
                "postgres": {"type": "postgres", "default_schema": "dev_silver"},
            },
            "datasets": {
                "bronze": {
                    "backend": "s3",
                    "bucket_name": "dev-bronze",
                    "prefix": "bronze",
                    "format": "json",
                    "compression": "zstd",
                },
                "silver": {
                    "backend": "s3",
                    "bucket_name": "dev-silver",
                    "prefix": "silver",
                    "format": "parquet",
                    "compression": "snappy",
                    "partition_cols": ["year", "month", "day"],
                },
                "gold": {
                    "backend": "s3",
                    "bucket_name": "dev-gold",
                    "prefix": "gold",
                    "format": "parquet",
                    "compression": "snappy",
                },
            },
        },
    }


def _make_preprocessing_payload(
    *,
    diag_window: int = 20,
    ma_window: int = 20,
    random_state: int | None = None,
) -> dict[str, Any]:
    return {
        "gap_thresholds": {"short_ratio": 0.10, "medium_ratio": 0.25},
        "missing_value_diagnosis": {
            "lookback_window_size": diag_window,
            "co_missing_threshold_ratio": 0.95,
        },
        "missing_value_imputation": {
            "moving_average": {"rolling_window": ma_window, "reversion_speed": 0.5},
            "kalman": {"transition_covariance": 0.05, "observation_covariance": 1.0},
        },
        "outlier_diagnosis": {
            "iqr": {"multiplier": 1.5},
            "zscore": {"threshold": 3.0},
            "isolation_forest": {"contamination": 0.05, "random_state": random_state},
        },
        "outlier_refinement": {"clipping": {"multiplier": 1.5}},
    }


def _make_source_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "asset_class": "market",
        "provider": "KIS",
        "schema_id": "kis_schema",
        "description": "KIS test source",
        "path": "/api/test",
        "chunk_size": 100,
        "base_date": "20200101",
        "schedule_group": "asia",
        "catalog": {
            "file": "data/metadata/vendor_symbols.csv",
            "param_columns": {"ISCD": "vendor_symbol"},
        },
    }
    payload.update(overrides)
    return payload


def _make_schema_policy_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "provider": "KIS",
        "payload_type": "dict",
        "explode_targets": ["output2"],
        "drop_columns": ["rt_cd"],
        "columns": {
            "stck_bsop_date": {"name": "trade_date", "type": "date"},
            "close_px": {"name": "close", "type": "float32"},
        },
    }
    payload.update(overrides)
    return payload


def _make_pipeline_payload(
    *,
    random_state: int | None = None,
    diag_window: int = 20,
    ma_window: int = 20,
    gold_lookback: int = 20,
) -> dict[str, Any]:
    return {
        "sources": {"kis_idx": _make_source_payload()},
        "schemas": {"kis_schema": _make_schema_policy_payload()},
        "preprocessing": _make_preprocessing_payload(
            diag_window=diag_window,
            ma_window=ma_window,
            random_state=random_state,
        ),
        "workflows": {
            "bronze_asia": {
                "description": "bronze",
                "layer": "bronze",
                "target_dataset": "bronze",
                "selector": {"schedule_group": "asia", "sources": ["kis_idx"]},
            },
            "silver_asia": {
                "description": "silver",
                "layer": "silver",
                "upstream": "bronze_asia",
                "source_dataset": "bronze",
                "target_dataset": "silver",
            },
            "gold_asia": {
                "description": "gold",
                "layer": "gold",
                "upstream": "silver_asia",
                "source_dataset": "silver",
                "target_dataset": "gold",
                "lookback_trading_days": gold_lookback,
                "max_search_days": max(40, gold_lookback),
            },
        },
    }


def _make_feature_payload() -> dict[str, Any]:
    return {
        "target": {
            "source_price": "kospi_close",
            "target_name": "target_return_20d",
            "forecast_horizon_days": 20,
            "regime_window_days": 60,
            "clamp_sigma": 3.0,
        },
        "features": [
            {
                "task_name": "TrendMomentum",
                "params": {
                    "source_price": "_close",
                    "return_lookback_days": [5, 20],
                    "moving_average_ratios": [{"short_window_days": 5, "long_window_days": 20}],
                    "risk_adjusted_window_days": 20,
                },
            },
            {
                "task_name": "CalendarSeasonality",
                "params": {"enable_cyclical_month_encoding": True, "period_end_threshold_days": 3},
            },
        ],
    }


# ==============================================================================
# 1. BaseConfig & GlobalConfig 불변식
# ==============================================================================
def test_base_config_enforces_extra_forbid_whitespace_strip_and_immutability() -> None:
    # 준비 (Arrange)
    padded_filename = "  app.log  "

    # 실행 (Act)
    cfg = LoggingConfig(level="INFO", filename=padded_filename)
    with pytest.raises(ValidationError) as exc_blank:
        LoggingConfig(level="INFO", filename="   ")
    with pytest.raises(ValidationError) as exc_extra:
        LoggingConfig.model_validate({"level": "INFO", "unknown_key": 1})
    with pytest.raises(ValidationError) as exc_frozen:
        cfg.level = "DEBUG"  # type: ignore[misc]

    # 검증 (Assert)
    assert cfg.filename == "app.log"
    assert exc_blank.value.error_count() >= 1
    assert exc_extra.value.error_count() >= 1
    assert exc_frozen.value.error_count() >= 1


@pytest.mark.parametrize("non_finite", [float("inf"), float("nan")])
def test_base_config_rejects_non_finite_floats(non_finite: float) -> None:
    # 준비 (Arrange) — 상한 없는 양수 필드(gt=0.0)에 YAML .inf/.nan 유입 시나리오
    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_info:
        IOPolicyConfig(retry_backoff_factor=non_finite)

    # 검증 (Assert)
    assert exc_info.value.error_count() >= 1


def test_paths_config_strips_valid_strings_and_rejects_blank_path() -> None:
    # 준비 (Arrange)
    padded_str = "  custom_data  "
    path_obj = Path("custom_artifacts")

    # 실행 (Act)
    cfg = PathsConfig(data_root=padded_str, artifact_root=path_obj)
    with pytest.raises(ValidationError) as exc_blank:
        PathsConfig(data_root="   ")  # type: ignore[arg-type]

    # 검증 (Assert)
    assert cfg.data_root == Path("custom_data")
    assert cfg.artifact_root == path_obj
    assert "빈 문자열" in str(exc_blank.value)


def test_postgres_pool_bounds_and_global_seed_boundaries() -> None:
    # 준비 (Arrange)
    max_uint32 = 2**32 - 1

    # 실행 (Act)
    equal_pool = PostgresPoolConfig(min_size=5, max_size=5)
    min_seed = GlobalConfig(seed=0)
    max_seed = GlobalConfig(seed=max_uint32)
    with pytest.raises(ValidationError) as exc_pool:
        PostgresPoolConfig(min_size=6, max_size=5)
    with pytest.raises(ValidationError) as exc_neg_seed:
        GlobalConfig(seed=-1)
    with pytest.raises(ValidationError) as exc_over_seed:
        GlobalConfig(seed=max_uint32 + 1)

    # 검증 (Assert)
    assert equal_pool.min_size == 5
    assert min_seed.seed == 0
    assert max_seed.seed == max_uint32
    assert "min_size" in str(exc_pool.value)
    assert exc_neg_seed.value.error_count() >= 1
    assert exc_over_seed.value.error_count() >= 1


def test_storage_config_resolves_discriminated_backends_and_rejects_bad_partition_cols() -> None:
    # 준비 (Arrange)
    storage_payload = _make_global_payload()["storage"]

    # 실행 (Act)
    valid = StorageConfig.model_validate(storage_payload)
    with pytest.raises(ValidationError) as exc_blank_col:
        DatasetStorageConfig(
            backend="s3",
            bucket_name="b",
            prefix="p",
            format="parquet",
            partition_cols=["year", "  "],
        )
    with pytest.raises(ValidationError) as exc_dup_col:
        DatasetStorageConfig(
            backend="s3",
            bucket_name="b",
            prefix="p",
            format="parquet",
            partition_cols=["year", "year"],
        )

    # 검증 (Assert)
    assert isinstance(valid.backends["s3"], S3BackendConfig)
    assert isinstance(valid.backends["postgres"], PostgresBackendConfig)
    assert "partition_cols" in str(exc_blank_col.value)
    assert "partition_cols" in str(exc_dup_col.value)


def test_storage_config_rejects_blank_keys_missing_backend_and_non_s3_backend_ref() -> None:
    # 준비 (Arrange)
    blank_backend_key = {"backends": {"   ": {"type": "s3", "region": "ap-northeast-2"}}}
    blank_dataset_key = {
        "backends": {"s3": {"type": "s3", "region": "ap-northeast-2"}},
        "datasets": {"   ": {"backend": "s3", "bucket_name": "b", "prefix": "p", "format": "json"}},
    }
    missing_ref = {
        "backends": {},
        "datasets": {"bronze": {"backend": "missing", "bucket_name": "b", "prefix": "p", "format": "json"}},
    }
    postgres_ref = {
        "backends": {"pg": {"type": "postgres", "default_schema": "dev"}},
        "datasets": {"bronze": {"backend": "pg", "bucket_name": "b", "prefix": "p", "format": "json"}},
    }

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_blank_backend:
        StorageConfig.model_validate(blank_backend_key)
    with pytest.raises(ValidationError) as exc_blank_dataset:
        StorageConfig.model_validate(blank_dataset_key)
    with pytest.raises(ValidationError) as exc_missing:
        StorageConfig.model_validate(missing_ref)
    with pytest.raises(ValidationError) as exc_non_s3:
        StorageConfig.model_validate(postgres_ref)

    # 검증 (Assert)
    assert "storage.backends" in str(exc_blank_backend.value)
    assert "storage.datasets" in str(exc_blank_dataset.value)
    assert "미정의 스토리지 백엔드" in str(exc_missing.value)
    assert "'s3' 타입 백엔드만" in str(exc_non_s3.value)


# ==============================================================================
# 2. FeatureConfig 도메인 불변식
# ==============================================================================
def test_trend_momentum_and_window_pair_reject_invalid_order_min_days_and_duplicates() -> None:
    # 준비 (Arrange)
    valid_pair = WindowPairConfig(short_window_days=5, long_window_days=20)

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_pair_order:
        WindowPairConfig(short_window_days=20, long_window_days=20)
    with pytest.raises(ValidationError) as exc_min_day:
        TrendMomentumParamsConfig(
            source_price="_close",
            return_lookback_days=[0, 5],
            moving_average_ratios=[valid_pair],
            risk_adjusted_window_days=20,
        )
    with pytest.raises(ValidationError) as exc_dup_lookback:
        TrendMomentumParamsConfig(
            source_price="_close",
            return_lookback_days=[5, 5],
            moving_average_ratios=[valid_pair],
            risk_adjusted_window_days=20,
        )
    with pytest.raises(ValidationError) as exc_dup_pair:
        TrendMomentumParamsConfig(
            source_price="_close",
            return_lookback_days=[5],
            moving_average_ratios=[valid_pair, valid_pair],
            risk_adjusted_window_days=20,
        )

    # 검증 (Assert)
    assert "short_window_days" in str(exc_pair_order.value)
    assert "1 이상" in str(exc_min_day.value)
    assert "중복된 기간" in str(exc_dup_lookback.value)
    assert "중복된 윈도우 쌍" in str(exc_dup_pair.value)


def test_volatility_risk_enforces_sample_std_min_window_of_two() -> None:
    # 준비 (Arrange)
    short_one_pair = WindowPairConfig(short_window_days=1, long_window_days=10)
    valid_pair = WindowPairConfig(short_window_days=2, long_window_days=10)

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_lookback:
        VolatilityRiskParamsConfig(
            source_price="_close",
            volatility_lookback_days=[1, 20],
            volatility_regime_windows=valid_pair,
            higher_moments_window_days=4,
            price_range_window_days=1,
        )
    with pytest.raises(ValidationError) as exc_regime:
        VolatilityRiskParamsConfig(
            source_price="_close",
            volatility_lookback_days=[2, 20],
            volatility_regime_windows=short_one_pair,
            higher_moments_window_days=4,
            price_range_window_days=1,
        )

    # 검증 (Assert)
    assert "2 이상" in str(exc_lookback.value)
    assert "short_window_days" in str(exc_regime.value)


def test_feature_config_discriminated_union_and_unique_task_names() -> None:
    # 준비 (Arrange)
    payload = _make_feature_payload()
    dup_payload = _make_feature_payload()
    dup_payload["features"].append(dup_payload["features"][1])

    # 실행 (Act)
    cfg = FeatureConfig.model_validate(payload)
    with pytest.raises(ValidationError) as exc_dup:
        FeatureConfig.model_validate(dup_payload)

    # 검증 (Assert)
    assert isinstance(cfg.features[0], TrendMomentumTaskConfig)
    assert isinstance(cfg.features[1], CalendarSeasonalityTaskConfig)
    assert "중복된 피처 태스크" in str(exc_dup.value)


# ==============================================================================
# 3. Pipeline 서브 스키마(Sources · Schemas · Preprocessing · Workflows) 불변식
# ==============================================================================
def test_source_catalog_rejects_blank_mappings_bad_filters_and_partial_reference_tuples() -> None:
    # 준비 (Arrange)
    bad_filters = ({"": "ACTIVE"}, {"status": "  "}, {"exchange": []}, {"exchange": ["KFE", " "]})

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_param_key:
        SourceCatalogConfig(file="meta.csv", param_columns={"": "col"})
    with pytest.raises(ValidationError) as exc_param_val:
        SourceCatalogConfig(file="meta.csv", param_columns={"ISCD": "   "})
    with pytest.raises(ValidationError) as exc_master:
        SourceCatalogConfig(
            file="vendor.csv",
            master_file="indices.csv",
            master_key_column="symbol",
            param_columns={"k": "v"},
        )
    with pytest.raises(ValidationError) as exc_exchange:
        SourceCatalogConfig(
            file="equities.csv",
            exchanges_file="exchanges.csv",
            param_columns={"k": "v"},
        )
    filter_errors: list[ValidationError] = []
    for bad_filter in bad_filters:
        with pytest.raises(ValidationError) as exc_filter:
            SourceCatalogConfig(file="meta.csv", filter=bad_filter, param_columns={"k": "v"})
        filter_errors.append(exc_filter.value)

    # 검증 (Assert)
    assert "param_columns" in str(exc_param_key.value)
    assert "param_columns" in str(exc_param_val.value)
    assert "함께 지정" in str(exc_master.value)
    assert "반드시 함께 지정" in str(exc_exchange.value)
    assert len(filter_errors) == len(bad_filters)
    assert all("catalog.filter" in str(err) for err in filter_errors)


def test_source_endpoint_validates_calendar_base_date_and_schedule_group_sources() -> None:
    # 준비 (Arrange)
    leap_payload = _make_source_payload(base_date="20240229")
    non_leap_payload = _make_source_payload(base_date="20230229")
    csv_schedule_payload = _make_source_payload(
        schedule_group=None,
        catalog={
            "file": "data/metadata/vendor_symbols.csv",
            "schedule_group_column": "schedule_group",
            "param_columns": {"ISCD": "vendor_symbol"},
        },
    )
    missing_schedule_payload = _make_source_payload(schedule_group=None)

    # 실행 (Act)
    leap_ep = SourceEndpointConfig.model_validate(leap_payload)
    csv_schedule_ep = SourceEndpointConfig.model_validate(csv_schedule_payload)
    with pytest.raises(ValidationError) as exc_date:
        SourceEndpointConfig.model_validate(non_leap_payload)
    with pytest.raises(ValidationError) as exc_schedule:
        SourceEndpointConfig.model_validate(missing_schedule_payload)

    # 검증 (Assert)
    assert leap_ep.base_date == "20240229"
    assert csv_schedule_ep.schedule_group is None
    assert csv_schedule_ep.catalog.schedule_group_column == "schedule_group"
    assert "유효하지 않은 base_date" in str(exc_date.value)
    assert "schedule_group" in str(exc_schedule.value)


def test_schema_policy_enforces_trade_date_uniqueness_drop_disjoint_and_list_contract() -> None:
    # 준비 (Arrange)
    valid_list_payload = _make_schema_policy_payload(
        payload_type="list",
        explode_targets=[],
        drop_columns=[],
        columns={"ts": {"name": "trade_date", "type": "datetime"}},
    )
    dup_target_payload = _make_schema_policy_payload(
        columns={
            "dt": {"name": "trade_date", "type": "date"},
            "a": {"name": "close", "type": "float32"},
            "b": {"name": "close", "type": "float32"},
        }
    )

    # 실행 (Act)
    valid_list = SchemaPolicyConfig.model_validate(valid_list_payload)
    with pytest.raises(ValidationError) as exc_dup_target:
        SchemaPolicyConfig.model_validate(dup_target_payload)
    with pytest.raises(ValidationError) as exc_overlap:
        SchemaPolicyConfig.model_validate(_make_schema_policy_payload(drop_columns=["close_px"]))
    with pytest.raises(ValidationError) as exc_no_trade_date:
        SchemaPolicyConfig.model_validate(
            _make_schema_policy_payload(columns={"c": {"name": "close", "type": "float32"}})
        )
    with pytest.raises(ValidationError) as exc_bad_date_type:
        SchemaPolicyConfig.model_validate(
            _make_schema_policy_payload(columns={"dt": {"name": "trade_date", "type": "string"}})
        )
    with pytest.raises(ValidationError) as exc_list_explode:
        SchemaPolicyConfig.model_validate(
            _make_schema_policy_payload(payload_type="list", explode_targets=["obs"])
        )

    # 검증 (Assert)
    assert valid_list.payload_type == "list"
    assert "중복 타겟 컬럼명" in str(exc_dup_target.value)
    assert "동시에 지정된 원천 필드" in str(exc_overlap.value)
    assert "'trade_date'" in str(exc_no_trade_date.value)
    assert "'date' 또는 'datetime'" in str(exc_bad_date_type.value)
    assert "explode_targets" in str(exc_list_explode.value)


def test_schema_policy_rejects_blank_or_duplicate_metadata_lists_and_blank_column_keys() -> None:
    # 준비 (Arrange)
    dup_explode = _make_schema_policy_payload(explode_targets=["output1", "output1"])
    blank_drop = _make_schema_policy_payload(drop_columns=["   "])
    blank_col_key = _make_schema_policy_payload(
        columns={
            "   ": {"name": "trade_date", "type": "date"},
        }
    )

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_explode:
        SchemaPolicyConfig.model_validate(dup_explode)
    with pytest.raises(ValidationError) as exc_drop:
        SchemaPolicyConfig.model_validate(blank_drop)
    with pytest.raises(ValidationError) as exc_col_key:
        SchemaPolicyConfig.model_validate(blank_col_key)

    # 검증 (Assert)
    assert "explode_targets" in str(exc_explode.value)
    assert "drop_columns" in str(exc_drop.value)
    assert "columns" in str(exc_col_key.value)


def test_preprocessing_gap_thresholds_and_with_default_seed() -> None:
    # 준비 (Arrange)
    unseeded = PreprocessingConfig.model_validate(_make_preprocessing_payload(random_state=None))
    zero_seeded = PreprocessingConfig.model_validate(_make_preprocessing_payload(random_state=0))

    # 실행 (Act)
    inherited = unseeded.with_default_seed(77)
    preserved_zero = zero_seeded.with_default_seed(77)
    with pytest.raises(ValidationError) as exc_gap:
        GapThresholdsConfig(short_ratio=0.25, medium_ratio=0.25)

    # 검증 (Assert) — None만 상속(원본 불변), 명시적 0은 덮어쓰지 않고 동일 인스턴스 반환
    assert "short_ratio" in str(exc_gap.value)
    assert unseeded.outlier_diagnosis.isolation_forest.random_state is None
    assert inherited is not unseeded
    assert inherited.outlier_diagnosis.isolation_forest.random_state == 77
    assert preserved_zero is zero_seeded
    assert preserved_zero.outlier_diagnosis.isolation_forest.random_state == 0


def test_workflow_selector_and_gold_lookback_bounds() -> None:
    # 준비 (Arrange)
    equal_gold_kwargs: dict[str, Any] = {
        "description": "gold",
        "layer": "gold",
        "upstream": "silver_asia",
        "source_dataset": "silver",
        "target_dataset": "gold",
        "lookback_trading_days": 20,
        "max_search_days": 20,
    }

    # 실행 (Act)
    equal_gold = GoldWorkflowConfig(**equal_gold_kwargs)
    with pytest.raises(ValidationError) as exc_gold:
        GoldWorkflowConfig(**{**equal_gold_kwargs, "max_search_days": 19})
    with pytest.raises(ValidationError) as exc_dup_asset:
        WorkflowSelectorConfig(schedule_group="asia", asset_classes=["market", "market"])
    with pytest.raises(ValidationError) as exc_blank_source:
        WorkflowSelectorConfig(schedule_group="asia", sources=["  "])

    # 검증 (Assert)
    assert equal_gold.max_search_days == 20
    assert "max_search_days" in str(exc_gold.value)
    assert "selector.asset_classes" in str(exc_dup_asset.value)
    assert "selector.sources" in str(exc_blank_source.value)


# ==============================================================================
# 4. PipelineConfig & ConfigManager 교차 참조 및 전역 시드 상속 불변식
# ==============================================================================
def test_pipeline_validates_source_schema_references_and_blank_top_level_keys() -> None:
    # 준비 (Arrange)
    valid_payload = _make_pipeline_payload()
    missing_schema = _make_pipeline_payload()
    missing_schema["sources"]["kis_idx"]["schema_id"] = "nonexistent_schema"
    provider_mismatch = _make_pipeline_payload()
    provider_mismatch["schemas"]["kis_schema"]["provider"] = "FRED"
    blank_source_key = _make_pipeline_payload()
    blank_source_key["sources"]["   "] = _make_source_payload()

    # 실행 (Act)
    valid = PipelineConfig.model_validate(valid_payload)
    with pytest.raises(ValidationError) as exc_missing_schema:
        PipelineConfig.model_validate(missing_schema)
    with pytest.raises(ValidationError) as exc_provider:
        PipelineConfig.model_validate(provider_mismatch)
    with pytest.raises(ValidationError) as exc_blank_key:
        PipelineConfig.model_validate(blank_source_key)

    # 검증 (Assert)
    assert isinstance(valid.workflows["bronze_asia"], BronzeWorkflowConfig)
    assert isinstance(valid.workflows["silver_asia"], SilverWorkflowConfig)
    assert isinstance(valid.workflows["gold_asia"], GoldWorkflowConfig)
    assert "미정의 스키마" in str(exc_missing_schema.value)
    assert "공급자" in str(exc_provider.value)
    assert "pipeline.sources" in str(exc_blank_key.value)


def test_pipeline_validates_workflow_dag_layer_order_and_dataset_continuity() -> None:
    # 준비 (Arrange)
    bad_selector = _make_pipeline_payload()
    bad_selector["workflows"]["bronze_asia"]["selector"]["sources"] = ["missing_source"]

    self_loop = _make_pipeline_payload()
    self_loop["workflows"]["silver_asia"]["target_dataset"] = "bronze"

    missing_upstream = _make_pipeline_payload()
    missing_upstream["workflows"]["silver_asia"]["upstream"] = "ghost_bronze"

    wrong_layer = _make_pipeline_payload()
    wrong_layer["workflows"]["gold_asia"]["upstream"] = "bronze_asia"
    wrong_layer["workflows"]["gold_asia"]["source_dataset"] = "bronze"

    bad_dataset_chain = _make_pipeline_payload()
    bad_dataset_chain["workflows"]["gold_asia"]["source_dataset"] = "bronze"

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_selector:
        PipelineConfig.model_validate(bad_selector)
    with pytest.raises(ValidationError) as exc_loop:
        PipelineConfig.model_validate(self_loop)
    with pytest.raises(ValidationError) as exc_upstream:
        PipelineConfig.model_validate(missing_upstream)
    with pytest.raises(ValidationError) as exc_layer:
        PipelineConfig.model_validate(wrong_layer)
    with pytest.raises(ValidationError) as exc_chain:
        PipelineConfig.model_validate(bad_dataset_chain)

    # 검증 (Assert)
    assert "미정의 소스" in str(exc_selector.value)
    assert "동일할 수 없습니다" in str(exc_loop.value)
    assert "존재하지 않습니다" in str(exc_upstream.value)
    assert "'silver' 계층이어야" in str(exc_layer.value)
    assert "target_dataset" in str(exc_chain.value)


def test_pipeline_enforces_gold_lookback_against_both_preprocessing_windows() -> None:
    # 준비 (Arrange)
    diag_binding = _make_pipeline_payload(diag_window=30, ma_window=10, gold_lookback=25)
    ma_binding = _make_pipeline_payload(diag_window=10, ma_window=30, gold_lookback=25)

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_diag:
        PipelineConfig.model_validate(diag_binding)
    with pytest.raises(ValidationError) as exc_ma:
        PipelineConfig.model_validate(ma_binding)

    # 검증 (Assert)
    assert "전처리 최소 요구 윈도우" in str(exc_diag.value)
    assert "전처리 최소 요구 윈도우" in str(exc_ma.value)


def test_config_manager_inherits_global_seed_across_validate_and_init_entrypoints() -> None:
    # 준비 (Arrange)
    global_zero_seed = GlobalConfig.model_validate(_make_global_payload(seed=0))
    pipeline_unseeded = PipelineConfig.model_validate(_make_pipeline_payload(random_state=None))
    pipeline_explicit_zero = PipelineConfig.model_validate(_make_pipeline_payload(random_state=0))

    # 실행 (Act)
    via_validate = ConfigManager.model_validate(
        {
            "env": "dev",
            "global": _make_global_payload(seed=123),
            "pipeline": _make_pipeline_payload(random_state=None),
        }
    )
    via_init_zero_seed = ConfigManager(env="dev", global_config=global_zero_seed, pipeline=pipeline_unseeded)
    via_init_explicit = ConfigManager(
        env="dev",
        global_config=GlobalConfig.model_validate(_make_global_payload(seed=99)),
        pipeline=pipeline_explicit_zero,
    )

    # 검증 (Assert)
    assert via_validate.pipeline is not None
    assert via_validate.pipeline.preprocessing.outlier_diagnosis.isolation_forest.random_state == 123
    assert via_init_zero_seed.pipeline is not None
    assert via_init_zero_seed.pipeline.preprocessing.outlier_diagnosis.isolation_forest.random_state == 0
    assert via_init_explicit.pipeline is not None
    assert via_init_explicit.pipeline.preprocessing.outlier_diagnosis.isolation_forest.random_state == 0


def test_config_manager_rejects_unregistered_source_and_target_datasets() -> None:
    # 준비 (Arrange) — gold 삭제(target_dataset 위반) 및 silver 삭제(source_dataset·target_dataset 위반)
    missing_gold = _make_global_payload()
    del missing_gold["storage"]["datasets"]["gold"]

    missing_silver = _make_global_payload()
    del missing_silver["storage"]["datasets"]["silver"]

    # 실행 (Act)
    with pytest.raises(ValidationError) as exc_target:
        ConfigManager.model_validate(
            {"env": "dev", "global": missing_gold, "pipeline": _make_pipeline_payload()}
        )
    with pytest.raises(ValidationError) as exc_source:
        ConfigManager.model_validate(
            {"env": "dev", "global": missing_silver, "pipeline": _make_pipeline_payload()}
        )

    # 검증 (Assert)
    assert "gold_asia.target_dataset" in str(exc_target.value)
    assert "gold_asia.source_dataset" in str(exc_source.value)
