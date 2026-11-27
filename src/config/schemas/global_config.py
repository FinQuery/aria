"""전역 공통 설정(configs/global.yaml)의 Pydantic 스키마를 정의한다."""

from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from src.config.schemas.base import BaseConfig


# ==============================================================================
# Public API Classes
# ==============================================================================
class PathsConfig(BaseConfig):
    """전역 기본 디렉토리 경로 설정 스키마.

    Attributes:
        data_root (Path): 데이터 저장 루트 상대 경로.
        artifact_root (Path): 모델 및 실험 아티팩트 저장 루트 상대 경로.
        log_dir (Path): 로그 파일 저장 디렉토리 경로.
    """

    data_root: Path = Path("data")
    artifact_root: Path = Path("artifacts")
    log_dir: Path = Path("logs")


class LoggingConfig(BaseConfig):
    """전역 로깅 정책 스키마.

    Attributes:
        level (Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]): 로그 레벨.
        filename (str): 로그 파일명.
    """

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    filename: str = Field(default="app.log", min_length=1)


class S3StorageConfig(BaseConfig):
    """AWS S3 스토리지 프로필 스키마.

    Attributes:
        type (Literal["s3"]): Discriminated Union 판별자.
        region (str): AWS 리전명.
        bucket_name (str): S3 버킷명.
        prefix (str | None): 객체 키 기본 접두사.
        partition_cols (list[str] | None): 파티셔닝 기준 컬럼 목록.
        tuning (dict[str, Any] | None): 전송/압축 튜닝 옵션.
    """

    type: Literal["s3"] = "s3"
    region: str = Field(min_length=1)
    bucket_name: str = Field(min_length=1)
    prefix: str | None = None
    partition_cols: list[str] | None = None
    tuning: dict[str, Any] | None = None


class PostgresStorageConfig(BaseConfig):
    """PostgreSQL 스토리지 프로필 스키마(비밀번호 제외).

    Attributes:
        type (Literal["postgres"]): Discriminated Union 판별자.
        host (str): 데이터베이스 호스트 주소.
        port (int): 데이터베이스 포트 번호 (1~65535).
        database (str): 데이터베이스 이름.
        user (str): 접속 사용자명.
        default_schema (str): 기본 스키마명.
        pool (dict[str, int]): 커넥션 풀 설정 매핑.
    """

    type: Literal["postgres"] = "postgres"
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1)
    user: str = Field(min_length=1)
    default_schema: str = Field(min_length=1)
    pool: dict[str, int] = Field(default_factory=dict)


StorageConfig = Annotated[
    S3StorageConfig | PostgresStorageConfig,
    Field(discriminator="type"),
]


class GlobalConfig(BaseConfig):
    """configs/global.yaml의 global 섹션에 대응하는 전역 공통 설정 스키마.

    Attributes:
        paths (PathsConfig): 전역 경로 설정.
        logging (LoggingConfig): 전역 로깅 설정.
        seed (int): 실험 및 연산 재현성을 위한 전역 랜덤 시드.
        storage (dict[str, StorageConfig]): 논리적 저장소 ID별 스토리지 프로필 매핑.
    """

    paths: PathsConfig = Field(default_factory=PathsConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    seed: int = 42
    storage: dict[str, StorageConfig] = Field(default_factory=dict)
