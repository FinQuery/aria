"""도메인별 커스텀 예외(pipeline · feature · dataset · model)의 계층·재시도 정책·문맥 단위 테스트."""

import json

import pytest

from src.exceptions import (
    AriaError,
    AuthError,
    BuilderDataMismatchError,
    BuilderError,
    BuilderServiceError,
    DataReadStreamError,
    DatasetError,
    DatasetSplitExecutionError,
    EmptyInputDataError,
    ExtractorError,
    FeatureCalculationExecutionError,
    FeatureError,
    FeatureInitializationError,
    FeatureServiceError,
    HttpError,
    ImputationExecutionError,
    InsufficientLookbackWindowError,
    LoaderError,
    LoaderValidationError,
    ModelArtifactError,
    ModelError,
    ModelNotFittedError,
    ModelTrainingExecutionError,
    NetworkConnectionError,
    OutlierDiagnosisExecutionError,
    OutlierRefinementExecutionError,
    PreprocessorError,
    PreprocessorFactoryError,
    PreprocessorServiceError,
    RateLimitError,
    ReaderError,
    ReaderInitializationError,
    ReaderServiceError,
    RequiredColumnNotFoundError,
    S3UploadError,
    TargetGenerationError,
    TransformerError,
    TransformerInitializationError,
    ZstdCompressionError,
)


# ==============================================================================
# 1. Pipeline — Extractor · HTTP Body Truncation · Retry Contract
# ==============================================================================
def test_http_error_body_truncation_exact_boundaries() -> None:
    # 준비 (Arrange)
    exact_limit_body = "x" * HttpError.MAX_BODY_LOG_LENGTH
    over_limit_body = "y" * (HttpError.MAX_BODY_LOG_LENGTH + 1)

    # 실행 (Act)
    empty_err = HttpError("empty body", status_code=500, response_body=None)
    exact_err = HttpError("exact body", status_code=400, response_body=exact_limit_body)
    truncated_err = HttpError(
        "long body",
        status_code=502,
        response_body=over_limit_body,
        should_retry=True,
    )

    # 검증 (Assert)
    assert empty_err.details == {"status_code": 500, "response_body_preview": "Empty"}
    assert empty_err.should_retry is False
    assert exact_err.details["response_body_preview"] == exact_limit_body
    assert truncated_err.details["response_body_preview"] == (
        ("y" * HttpError.MAX_BODY_LOG_LENGTH) + "...(truncated)"
    )
    assert truncated_err.should_retry is True


def test_extractor_exceptions_hierarchy_defaults_and_retry_policy() -> None:
    # 준비 (Arrange)
    cause = TimeoutError("dns timeout")

    # 실행 (Act)
    net_with_url = NetworkConnectionError("timeout", url="https://api.example.com", original_exception=cause)
    net_without_url = NetworkConnectionError("timeout")
    rate_limit_default = RateLimitError()
    rate_limit_custom = RateLimitError(retry_after=120)
    auth_default = AuthError("unauthorized")
    auth_forbidden = AuthError("forbidden", status_code=403)

    # 검증 (Assert)
    assert isinstance(net_with_url, ExtractorError)
    assert net_with_url.should_retry is True
    assert net_with_url.details == {"url": "https://api.example.com"}
    assert net_with_url.original_exception is cause
    assert net_without_url.details == {}

    assert isinstance(rate_limit_default, HttpError)
    assert rate_limit_default.should_retry is True
    assert rate_limit_default.retry_after == 60
    assert rate_limit_default.details["status_code"] == 429
    assert rate_limit_custom.retry_after == 120
    assert rate_limit_custom.details["retry_after"] == 120

    assert isinstance(auth_default, HttpError)
    assert auth_default.should_retry is False
    assert auth_default.details["status_code"] == 401
    assert auth_forbidden.details["status_code"] == 403


# ==============================================================================
# 2. Pipeline — Transformer · Loader · Reader · Builder · Preprocessor
# ==============================================================================
def test_pipeline_transient_io_errors_allow_retry_and_record_context() -> None:
    # 준비 (Arrange)
    cause = OSError("connection reset")

    # 실행 (Act)
    s3_err = S3UploadError(
        "upload failed",
        bucket_name="data-pipeline-dev-bronze",
        s3_key="bronze/k.zst",
        upload_id="up-1",
        is_multipart=True,
        original_exception=cause,
    )
    stream_err = DataReadStreamError(
        "stream cut",
        source_path="s3://bucket/file.zst",
        chunk_index=3,
        original_exception=cause,
    )

    # 검증 (Assert)
    assert isinstance(s3_err, LoaderError)
    assert s3_err.should_retry is True
    assert s3_err.details == {
        "bucket_name": "data-pipeline-dev-bronze",
        "s3_key": "bronze/k.zst",
        "upload_id": "up-1",
        "is_multipart": True,
    }
    assert s3_err.original_exception is cause

    assert isinstance(stream_err, ReaderError)
    assert stream_err.should_retry is True
    assert stream_err.details == {"source_path": "s3://bucket/file.zst", "chunk_index": 3}
    assert stream_err.original_exception is cause


def test_pipeline_deterministic_errors_disable_retry_and_preserve_hierarchy() -> None:
    # 준비 (Arrange)
    cause = RuntimeError("root cause")

    # 실행 (Act)
    cases: list[tuple[AriaError, type[AriaError], dict[str, object]]] = [
        (
            TransformerInitializationError("init fail", original_exception=cause),
            TransformerError,
            {},
        ),
        (
            LoaderValidationError("bad dto", invalid_fields=["trade_date"]),
            LoaderError,
            {"invalid_fields": ["trade_date"], "dto_name": "ExtractedDTO"},
        ),
        (
            ZstdCompressionError("compress fail", data_size_bytes=1024, original_exception=cause),
            LoaderError,
            {"data_size_bytes": 1024},
        ),
        (
            ReaderInitializationError("client fail", provider_name="s3", original_exception=cause),
            ReaderError,
            {"provider_name": "s3"},
        ),
        (
            ReaderServiceError("bad route", target_reader="s3", invalid_path="bad://p"),
            ReaderError,
            {"target_reader": "s3", "invalid_path": "bad://p"},
        ),
        (
            ReaderServiceError("minimal"),
            ReaderError,
            {},
        ),
        (
            BuilderDataMismatchError("count mismatch", df_count=3, job_count=2),
            BuilderError,
            {"df_count": 3, "job_count": 2},
        ),
        (
            EmptyInputDataError("empty df"),
            PreprocessorError,
            {},
        ),
        (
            InsufficientLookbackWindowError("short window", current_length=5, required_window_size=20),
            PreprocessorError,
            {"current_length": 5, "required_window_size": 20},
        ),
        (
            ImputationExecutionError("kalman fail", imputer_type="kalman", target_assets=["kospi"]),
            PreprocessorError,
            {"imputer_type": "kalman", "target_assets": ["kospi"]},
        ),
        (
            OutlierDiagnosisExecutionError("iqr fail", strategy_type="iqr", original_exception=cause),
            PreprocessorError,
            {"strategy_type": "iqr"},
        ),
        (
            OutlierRefinementExecutionError("clip fail", refinement_policy="clipping", original_exception=cause),
            PreprocessorError,
            {"refinement_policy": "clipping"},
        ),
    ]

    # 검증 (Assert)
    for err, expected_parent, expected_details in cases:
        assert isinstance(err, expected_parent)
        assert err.should_retry is False
        assert err.details == expected_details
        assert json.loads(json.dumps(err.to_dict()))["error_type"] == type(err).__name__


@pytest.mark.parametrize(
    ("exc_cls", "expected_parent"),
    [
        (BuilderServiceError, BuilderError),
        (PreprocessorFactoryError, PreprocessorError),
        (PreprocessorServiceError, PreprocessorError),
        (FeatureServiceError, FeatureError),
    ],
)
def test_service_and_factory_errors_propagate_original_exception_and_hierarchy(
    exc_cls: type[AriaError],
    expected_parent: type[AriaError],
) -> None:
    # 준비 (Arrange)
    cause = KeyError("missing_col")

    # 실행 (Act)
    with_cause = exc_cls("wrapped failure", original_exception=cause)
    without_cause = exc_cls("plain failure")

    # 검증 (Assert)
    assert isinstance(with_cause, expected_parent)
    assert with_cause.should_retry is False
    assert with_cause.original_exception is cause
    assert with_cause.details == {"original_exception_type": "KeyError"}
    assert "(Caused by: KeyError)" in str(with_cause)
    assert json.loads(json.dumps(with_cause.to_dict()))["error_type"] == exc_cls.__name__
    assert without_cause.should_retry is False
    assert without_cause.original_exception is None
    assert without_cause.details == {}


# ==============================================================================
# 3. Feature · Dataset · Model Domain Exceptions
# ==============================================================================
def test_feature_domain_exceptions_context_and_defaults() -> None:
    # 준비 (Arrange)
    cause = ZeroDivisionError("division by zero")

    # 실행 (Act)
    init_with_task = FeatureInitializationError("bad param", task_name="TrendMomentum", original_exception=cause)
    init_no_task = FeatureInitializationError("bad param")
    missing_col_default = RequiredColumnNotFoundError("missing", missing_columns=["close"])
    missing_col_named = RequiredColumnNotFoundError("missing", missing_columns=["vol"], task_name="VolatilityRisk")
    calc_err = FeatureCalculationExecutionError(
        "calc fail",
        feature_name="ret_20d",
        task_name="TrendMomentum",
        original_exception=cause,
    )
    target_err = TargetGenerationError("shift fail", original_exception=cause)

    # 검증 (Assert)
    for err in (init_with_task, init_no_task, missing_col_default, missing_col_named, calc_err, target_err):
        assert isinstance(err, FeatureError)
        assert err.should_retry is False
        assert json.loads(json.dumps(err.to_dict()))["error_type"] == type(err).__name__

    assert init_with_task.details == {"task_name": "TrendMomentum"}
    assert init_with_task.original_exception is cause
    assert init_no_task.details == {}
    assert missing_col_default.details == {"missing_columns": ["close"], "task_name": "UnknownTask"}
    assert missing_col_named.details == {"missing_columns": ["vol"], "task_name": "VolatilityRisk"}
    assert calc_err.details == {"feature_name": "ret_20d", "task_name": "TrendMomentum"}
    assert target_err.details == {"target_horizon": 20}


def test_dataset_and_model_domain_exceptions_context_and_defaults() -> None:
    # 준비 (Arrange)
    cause = OSError("disk full")

    # 실행 (Act)
    split_err = DatasetSplitExecutionError("gap violation", original_exception=cause)
    not_fitted_empty = ModelNotFittedError("not fitted")
    not_fitted_full = ModelNotFittedError("not fitted", model_name="LightGBM", operation_type="predict")
    train_default_hp = ModelTrainingExecutionError("diverged", model_name="XGBoost", original_exception=cause)
    train_with_hp = ModelTrainingExecutionError(
        "diverged",
        model_name="XGBoost",
        hyperparameters={"lr": 0.1},
    )
    artifact_err = ModelArtifactError(
        "save failed",
        artifact_path="artifacts/model.pkl",
        operation_type="save",
        original_exception=cause,
    )

    # 검증 (Assert)
    assert isinstance(split_err, DatasetError)
    assert split_err.should_retry is False
    assert split_err.details == {"split_mode": "train_test", "forecast_horizon": 20}
    assert split_err.original_exception is cause
    assert json.loads(json.dumps(split_err.to_dict()))["error_type"] == "DatasetSplitExecutionError"

    for err in (not_fitted_empty, not_fitted_full, train_default_hp, train_with_hp, artifact_err):
        assert isinstance(err, ModelError)
        assert err.should_retry is False
        assert json.loads(json.dumps(err.to_dict()))["error_type"] == type(err).__name__

    assert not_fitted_empty.details == {}
    assert not_fitted_full.details == {"model_name": "LightGBM", "operation_type": "predict"}
    assert train_default_hp.details == {"model_name": "XGBoost", "hyperparameters": {}}
    assert train_with_hp.details == {"model_name": "XGBoost", "hyperparameters": {"lr": 0.1}}
    assert artifact_err.details == {"artifact_path": "artifacts/model.pkl", "operation_type": "save"}
