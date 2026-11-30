"""메달리온 배치 워크플로우(configs/pipeline/workflows.yaml)의 Pydantic V2 스키마를 정의한다."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from src.config.schemas._validators import validate_non_empty_unique_strings
from src.config.schemas.base import BaseConfig
from src.config.schemas.pipeline.types import AssetClass, ScheduleGroup


# ==============================================================================
# Public API Classes
# ==============================================================================
class WorkflowSelectorConfig(BaseConfig):
    """Bronze 수집 대상을 메타데이터 속성으로 선택하는 셀렉터 스키마.

    Attributes:
        schedule_group (ScheduleGroup): 배치 스케줄 그룹 ("asia" 또는 "global").
        enabled_only (bool): 활성화된 소스·심볼만 포함할지 여부.
        asset_classes (list[AssetClass] | None): 특정 자산군으로 제한할 경우의 비어 있지 않은 목록.
        sources (list[str] | None): 특정 source_id로 제한할 경우의 비어 있지 않은 목록.
    """

    schedule_group: ScheduleGroup
    enabled_only: bool = True
    asset_classes: list[AssetClass] | None = Field(default=None, min_length=1)
    sources: list[str] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _validate_selector_lists(self) -> Self:
        """선택 목록 내 공백 원소 및 중복 항목이 없음을 검증한다."""
        # 1. asset_classes 공백·중복 차단 (공용 공변 시퀀스 검증기 재사용)
        if self.asset_classes is not None:
            validate_non_empty_unique_strings(self.asset_classes, "selector.asset_classes")

        # 2. sources 공백 문자열 및 중복 차단
        if self.sources is not None:
            validate_non_empty_unique_strings(self.sources, "selector.sources")

        return self


class BronzeWorkflowConfig(BaseConfig):
    """Bronze 계층(외부 API 원천 수집) 워크플로우 스키마.

    Attributes:
        description (str): 워크플로우 설명.
        layer (Literal["bronze"]): Discriminated Union 계층 판별자.
        target_dataset (str): 출력 논리 데이터셋 키 (global.storage.datasets 참조).
        selector (WorkflowSelectorConfig): 수집 대상 메타데이터 셀렉터.
        concurrency (int): 비동기 동시 실행 세마포어 한도.
        min_success_rate (float): 배치 정상 종료 최소 성공률 임계치.
    """

    description: str = Field(min_length=1)
    layer: Literal["bronze"]
    target_dataset: str = Field(min_length=1)
    selector: WorkflowSelectorConfig
    concurrency: int = Field(default=10, ge=1)
    min_success_rate: float = Field(default=0.70, gt=0.0, le=1.0)


class SilverWorkflowConfig(BaseConfig):
    """Silver 계층(원천 정규화 및 와이드 테이블 합성) 워크플로우 스키마.

    Attributes:
        description (str): 워크플로우 설명.
        layer (Literal["silver"]): Discriminated Union 계층 판별자.
        upstream (str): 선행 상류 Bronze 워크플로우 ID.
        source_dataset (str): 입력 논리 데이터셋 키.
        target_dataset (str): 출력 논리 데이터셋 키.
    """

    description: str = Field(min_length=1)
    layer: Literal["silver"]
    upstream: str = Field(min_length=1)
    source_dataset: str = Field(min_length=1)
    target_dataset: str = Field(min_length=1)


class GoldWorkflowConfig(BaseConfig):
    """Gold 계층(시계열 역산 조회 및 기본 전처리) 워크플로우 스키마.

    Attributes:
        description (str): 워크플로우 설명.
        layer (Literal["gold"]): Discriminated Union 계층 판별자.
        upstream (str): 선행 상류 Silver 워크플로우 ID.
        source_dataset (str): 입력 논리 데이터셋 키.
        target_dataset (str): 출력 논리 데이터셋 키.
        lookback_trading_days (int): 역산 확보 최소 거래일 수.
        max_search_days (int): 휴장일 포함 최대 역산 탐색 일수.
    """

    description: str = Field(min_length=1)
    layer: Literal["gold"]
    upstream: str = Field(min_length=1)
    source_dataset: str = Field(min_length=1)
    target_dataset: str = Field(min_length=1)
    lookback_trading_days: int = Field(default=20, ge=1)
    max_search_days: int = Field(default=40, ge=1)

    @model_validator(mode="after")
    def _validate_lookback_bounds(self) -> Self:
        """최대 역산 탐색 일수가 최소 룩백 거래일 이상임을 검증한다."""
        # 1. max_search_days >= lookback_trading_days 불변식 확인
        if self.max_search_days < self.lookback_trading_days:
            raise ValueError(
                f"gold 워크플로우 max_search_days({self.max_search_days})는 "
                f"lookback_trading_days({self.lookback_trading_days}) 이상이어야 합니다."
            )
        return self


WorkflowConfig = Annotated[
    BronzeWorkflowConfig | SilverWorkflowConfig | GoldWorkflowConfig,
    Field(discriminator="layer"),
]
