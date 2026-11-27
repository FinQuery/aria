"""전체 시스템 설정을 통합하는 최상위 ConfigManager 스키마를 정의한다."""

from typing import Any

from pydantic import ConfigDict, Field

from src.config.schemas.base import BaseConfig
from src.config.schemas.global_config import GlobalConfig

# ==============================================================================
# Constants & Configuration
# ==============================================================================
ALLOWED_DOMAINS: tuple[str, ...] = ("pipeline", "feature", "dataset", "model")  # 허용된 최상위 도메인 설정 슬롯 목록


# ==============================================================================
# Public API Classes
# ==============================================================================
class ConfigManager(BaseConfig):
    """애플리케이션 전체 설정을 담는 최상위 불변 통합 스키마.

    Attributes:
        env (str): 적용된 실행 환경명 (예: "dev", "prod").
        global_config (GlobalConfig): YAML의 "global" 섹션에 매핑되는 전역 설정.
        pipeline (dict[str, Any] | None): 데이터 파이프라인 도메인 설정 슬롯.
        feature (dict[str, Any] | None): 피처 엔지니어링 도메인 설정 슬롯.
        dataset (dict[str, Any] | None): 오프라인 데이터셋 도메인 설정 슬롯.
        model (dict[str, Any] | None): 모델링·평가 도메인 설정 슬롯.
    """

    model_config = ConfigDict(populate_by_name=True)

    env: str = Field(min_length=1)
    global_config: GlobalConfig = Field(alias="global")
    pipeline: dict[str, Any] | None = None
    feature: dict[str, Any] | None = None
    dataset: dict[str, Any] | None = None
    model: dict[str, Any] | None = None
