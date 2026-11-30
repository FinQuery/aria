"""전역 공통 설정(configs/global.yaml)의 Pydantic V2 스키마를 정의한다."""

from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import Field, field_validator, model_validator

from src.config.schemas._validators import (
    validate_non_empty_mapping_keys,
    validate_non_empty_unique_strings,
)
from src.config.schemas.base import BaseConfig


# ==============================================================================
# Public API Classes
# ==============================================================================
class PathsConfig(BaseConfig):
    """전역 기본 디렉토리 경로 설정 스키마.

    Attributes:
        data_root (Path): 데이터 저장 루트 경로.
        artifact_root (Path): 모델 및 실험 아티팩트 저장 루트 경로.
        log_dir (Path): 로그 파일 저장 디렉토리 경로.
    """

    data_root: Path = Path("data")
    artifact_root: Path = Path("artifacts")
    log_dir: Path = Path("logs")

    @field_validator("data_root", "artifact_root", "log_dir", mode="before")
    @classmethod
    def _reject_blank_path(cls, value: Any) -> Any:
        """빈 문자열 또는 공백 전용 문자열이 Path('.')로 침묵 변환되는 것을 차단한다."""
        # 1. 공백 문자열 차단 후 앞뒤 공백 정리
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("경로 설정값은 빈 문자열일 수 없습니다.")
            return stripped
        return value


class LoggingConfig(BaseConfig):
    """전역 로깅 정책 스키마.

    Attributes:
        level (Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]): 로그 레벨.
        filename (str): 로그 파일명.
    """

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    filename: str = Field(default="app.log", min_length=1)


class IOPolicyConfig(BaseConfig):
    """스토리지 네트워크/I/O 타임아웃 및 재시도 정책 스키마.

    Attributes:
        timeout_sec (int): I/O 최대 타임아웃(초).
        max_retries (int): 일시적 장애 시 최대 재시도 횟수.
        retry_backoff_factor (float): 지수 백오프 배율.
    """

    timeout_sec: int = Field(default=300, ge=1)
    max_retries: int = Field(default=3, ge=0)
    retry_backoff_factor: float = Field(default=2.0, gt=0.0)


class S3TuningConfig(BaseConfig):
    """AWS S3 멀티파트 업로드 및 동시성 튜닝 옵션 스키마.

    Attributes:
        multipart_threshold_mb (int): 멀티파트 업로드 전환 임계 크기(MB).
        max_concurrency (int): 최대 병렬 전송 스레드 수.
    """

    multipart_threshold_mb: int = Field(default=10, ge=1)
    max_concurrency: int = Field(default=10, ge=1)


class PostgresPoolConfig(BaseConfig):
    """PostgreSQL 커넥션 풀 정책 스키마.

    Attributes:
        min_size (int): 최소 유휴 커넥션 수.
        max_size (int): 최대 허용 커넥션 수.
        timeout_sec (int): 커넥션 획득 대기 타임아웃(초).
    """

    min_size: int = Field(default=1, ge=1)
    max_size: int = Field(default=5, ge=1)
    timeout_sec: int = Field(default=30, ge=1)

    @model_validator(mode="after")
    def _validate_pool_bounds(self) -> Self:
        """커넥션 풀 최소 크기가 최대 크기를 초과하지 않도록 검증한다."""
        # 1. min_size <= max_size 불변식 확인
        if self.min_size > self.max_size:
            raise ValueError(
                f"PostgreSQL 풀 min_size({self.min_size})는 max_size({self.max_size})보다 클 수 없습니다."
            )
        return self


class S3BackendConfig(BaseConfig):
    """AWS S3 / MinIO 물리 스토리지 백엔드 정책 스키마.

    Attributes:
        type (Literal["s3"]): Discriminated Union 판별자.
        region (str): AWS 리전명.
        io_policy (IOPolicyConfig): I/O 타임아웃·재시도 정책.
        tuning (S3TuningConfig): 전송 튜닝 옵션.
    """

    type: Literal["s3"] = "s3"
    region: str = Field(min_length=1)
    io_policy: IOPolicyConfig = Field(default_factory=IOPolicyConfig)
    tuning: S3TuningConfig = Field(default_factory=S3TuningConfig)


class PostgresBackendConfig(BaseConfig):
    """PostgreSQL 물리 스토리지 백엔드 정책 스키마(접속 민감정보 제외).

    host, port, database, user, password는 src.config.secrets.PostgresSettings로 분리 관리한다.

    Attributes:
        type (Literal["postgres"]): Discriminated Union 판별자.
        default_schema (str): 기본 대상 DB 스키마명.
        pool (PostgresPoolConfig): 커넥션 풀 정책.
    """

    type: Literal["postgres"] = "postgres"
    default_schema: str = Field(min_length=1)
    pool: PostgresPoolConfig = Field(default_factory=PostgresPoolConfig)


StorageBackendConfig = Annotated[
    S3BackendConfig | PostgresBackendConfig,
    Field(discriminator="type"),
]


class DatasetStorageConfig(BaseConfig):
    """전 도메인 공용 논리 데이터셋(Bronze/Silver/Gold 등) 저장소 카탈로그 스키마.

    Attributes:
        backend (str): global.storage.backends에 정의된 물리 백엔드 키.
        bucket_name (str): 대상 오브젝트 스토리지 버킷명.
        prefix (str): 레이어 최상위 오브젝트 키 접두사.
        format (Literal["json", "parquet", "csv"]): 직렬화 파일 포맷.
        compression (Literal["zstd", "snappy", "gzip", "none"]): 압축 코덱.
        partition_cols (list[str]): 하이브 스타일 파티셔닝 컬럼 목록.
    """

    backend: str = Field(min_length=1)
    bucket_name: str = Field(min_length=1)
    prefix: str = Field(min_length=1)
    format: Literal["json", "parquet", "csv"]
    compression: Literal["zstd", "snappy", "gzip", "none"] = "none"
    partition_cols: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_partition_cols(self) -> Self:
        """파티셔닝 컬럼에 공백 문자열이나 중복이 없는지 검증한다."""
        # 1. 공용 헬퍼로 빈 컬럼명 및 중복 컬럼명 차단
        validate_non_empty_unique_strings(self.partition_cols, "partition_cols")
        return self


class StorageConfig(BaseConfig):
    """물리 백엔드와 논리 데이터셋 카탈로그를 통합 관리하는 스토리지 스키마.

    Attributes:
        backends (dict[str, StorageBackendConfig]): 논리 백엔드 ID별 물리 정책 매핑.
        datasets (dict[str, DatasetStorageConfig]): 메달리온 레이어별 데이터셋 카탈로그 매핑.
    """

    backends: dict[str, StorageBackendConfig] = Field(default_factory=dict)
    datasets: dict[str, DatasetStorageConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_dataset_backend_refs(self) -> Self:
        """백엔드·데이터셋 키 공백을 차단하고 모든 논리 데이터셋의 S3 백엔드 참조를 검증한다."""
        # 1. 매핑 키 공백 문자열 차단
        validate_non_empty_mapping_keys(self.backends, "storage.backends")
        validate_non_empty_mapping_keys(self.datasets, "storage.datasets")

        # 2. 미등록 백엔드 및 비-S3 백엔드(postgres 등) 오참조 전수 검사
        missing_refs: list[str] = []
        invalid_backend_types: list[str] = []
        for dataset_name, dataset in self.datasets.items():
            backend = self.backends.get(dataset.backend)
            if backend is None:
                missing_refs.append(f"{dataset_name} -> '{dataset.backend}'")
            elif not isinstance(backend, S3BackendConfig):
                invalid_backend_types.append(
                    f"{dataset_name} -> '{dataset.backend}'(type='{backend.type}')"
                )

        if missing_refs:
            raise ValueError(
                f"미정의 스토리지 백엔드를 참조하는 데이터셋이 존재합니다: {', '.join(missing_refs)}"
            )
        if invalid_backend_types:
            raise ValueError(
                "오브젝트 스토리지 데이터셋은 's3' 타입 백엔드만 참조할 수 있습니다: "
                f"{', '.join(invalid_backend_types)}"
            )
        return self


class GlobalConfig(BaseConfig):
    """configs/global.yaml의 global 섹션에 대응하는 전역 공통 설정 스키마.

    Attributes:
        paths (PathsConfig): 전역 경로 설정.
        logging (LoggingConfig): 전역 로깅 설정.
        seed (int): 실험 및 연산 재현성을 위한 전역 랜덤 시드 (0 <= seed <= 2^32 - 1).
        storage (StorageConfig): 물리 백엔드 및 논리 데이터셋 카탈로그 설정.
    """

    paths: PathsConfig = Field(default_factory=PathsConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    storage: StorageConfig = Field(default_factory=StorageConfig)
