"""피처 엔지니어링 도메인(configs/feature.yaml)의 Pydantic V2 스키마를 정의한다."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from src.config.schemas.base import BaseConfig


# ==============================================================================
# Public API Classes
# ==============================================================================
class TargetFeatureConfig(BaseConfig):
    """학습 전용 예측 타겟(Label) 생성 정책 스키마.

    미래 구간 수익률을 산출하므로 추론(Inference) 경로와 격리 관리한다.

    Attributes:
        enabled (bool): 타겟 생성 활성화 여부.
        source_price (str): 타겟 산출 기준 가격 컬럼명.
        target_name (str): 생성될 타겟 컬럼명.
        forecast_horizon_days (int): 미래 예측 기간(거래일).
        use_adaptive_standardization (bool): 변동성 레짐 적응형 표준화 적용 여부.
        regime_window_days (int): 적응형 표준화 레짐 윈도우(거래일).
        clamp_sigma (float): 극단치 시그마 클램핑 상하한.
    """

    enabled: bool = True
    source_price: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    forecast_horizon_days: int = Field(ge=1)
    use_adaptive_standardization: bool = True
    regime_window_days: int = Field(ge=2)
    clamp_sigma: float = Field(gt=0.0)


class WindowPairConfig(BaseConfig):
    """단기·장기 이동 윈도우 쌍 스키마.

    Attributes:
        short_window_days (int): 단기 윈도우 크기(거래일).
        long_window_days (int): 장기 윈도우 크기(거래일).
    """

    short_window_days: int = Field(ge=1)
    long_window_days: int = Field(ge=1)

    @model_validator(mode="after")
    def _validate_window_order(self) -> Self:
        """단기 윈도우가 장기 윈도우보다 작음을 검증한다."""
        # 1. short < long 불변식 확인
        if self.short_window_days >= self.long_window_days:
            raise ValueError(
                f"short_window_days({self.short_window_days})는 "
                f"long_window_days({self.long_window_days})보다 작아야 합니다."
            )
        return self


class TrendMomentumParamsConfig(BaseConfig):
    """중기 추세 및 모멘텀 피처 파라미터 스키마.

    Attributes:
        source_price (str): 대상 가격 컬럼 접미사 또는 컬럼명.
        return_lookback_days (list[int]): 수익률 산출 룩백 기간 목록.
        moving_average_ratios (list[WindowPairConfig]): 이동평균 비율 윈도우 쌍 목록.
        risk_adjusted_window_days (int): 리스크 조정 모멘텀 윈도우(거래일).
    """

    source_price: str = Field(min_length=1)
    return_lookback_days: list[int] = Field(min_length=1)
    moving_average_ratios: list[WindowPairConfig] = Field(min_length=1)
    risk_adjusted_window_days: int = Field(ge=2)

    @model_validator(mode="after")
    def _validate_lookbacks(self) -> Self:
        """수익률 룩백 기간의 양수·중복 없음과 이동평균 윈도우 쌍 중복 없음을 검증한다."""
        # 1. 양수 및 중복 검증
        _validate_unique_min_days(self.return_lookback_days, "return_lookback_days", min_days=1)

        # 2. moving_average_ratios (short, long) 중복 쌍 차단
        pairs = [(pair.short_window_days, pair.long_window_days) for pair in self.moving_average_ratios]
        if len(set(pairs)) != len(pairs):
            raise ValueError(f"moving_average_ratios에 중복된 윈도우 쌍이 존재합니다: {pairs}")
        return self


class VolatilityRiskParamsConfig(BaseConfig):
    """변동성 및 리스크 레짐 피처 파라미터 스키마.

    Attributes:
        source_price (str): 대상 가격 컬럼 접미사 또는 컬럼명.
        volatility_lookback_days (list[int]): 변동성 산출 룩백 기간 목록.
        volatility_regime_windows (WindowPairConfig): 장·단기 변동성 레짐 윈도우 쌍.
        higher_moments_window_days (int): 왜도·첨도 등 고차 적률 윈도우(거래일).
        price_range_window_days (int): 가격 변동폭 산출 윈도우(거래일).
    """

    source_price: str = Field(min_length=1)
    volatility_lookback_days: list[int] = Field(min_length=1)
    volatility_regime_windows: WindowPairConfig
    higher_moments_window_days: int = Field(ge=4)
    price_range_window_days: int = Field(ge=1)

    @model_validator(mode="after")
    def _validate_lookbacks(self) -> Self:
        """변동성 산출 윈도우의 표본 분산 최소 기간(>=2) 및 중복 없음을 검증한다."""
        # 1. 변동성 룩백 기간 최소 2거래일 이상 및 중복 검증
        _validate_unique_min_days(self.volatility_lookback_days, "volatility_lookback_days", min_days=2)

        # 2. 변동성 레짐 단기 윈도우 최소 2거래일 이상 검증 (표본 표준편차 산출 보장)
        if self.volatility_regime_windows.short_window_days < 2:
            raise ValueError(
                "volatility_regime_windows.short_window_days는 표본 표준편차 산출을 위해 2 이상이어야 합니다: "
                f"{self.volatility_regime_windows.short_window_days}"
            )
        return self


class UsTreasurySpreadConfig(BaseConfig):
    """미국 장단기 국채 금리 스프레드 파라미터 스키마.

    Attributes:
        ten_year_yield (str): 미국 10년물 국채 금리 컬럼명.
        two_year_yield (str): 미국 2년물 국채 금리 컬럼명.
        change_lookback_days (int): 스프레드 변화율 룩백 기간(거래일).
    """

    ten_year_yield: str = Field(min_length=1)
    two_year_yield: str = Field(min_length=1)
    change_lookback_days: int = Field(ge=1)


class UsKrRateDifferenceConfig(BaseConfig):
    """한미 기준금리 격차 파라미터 스키마.

    Attributes:
        korea_base_rate (str): 한국 기준금리 컬럼명.
        us_base_rate (str): 미국 기준금리 컬럼명.
        momentum_window_days (int): 금리차 모멘텀 윈도우(거래일).
    """

    korea_base_rate: str = Field(min_length=1)
    us_base_rate: str = Field(min_length=1)
    momentum_window_days: int = Field(ge=1)


class UsKrMarketLagConfig(BaseConfig):
    """미국·한국 증시 시차 전이 피처 파라미터 스키마.

    Attributes:
        us_equity (str): 미국 주가지수 종가 컬럼명.
        korea_equity (str): 한국 주가지수 종가 컬럼명.
        time_lag_days (int): 시차(거래일).
    """

    us_equity: str = Field(min_length=1)
    korea_equity: str = Field(min_length=1)
    time_lag_days: int = Field(ge=1)


class CoinEquityCorrelationConfig(BaseConfig):
    """가상자산·증시 상관관계 피처 파라미터 스키마.

    Attributes:
        coin_price (str): 가상자산 종가 컬럼명.
        equity_price (str): 주가지수 종가 컬럼명.
        correlation_window_days (int): 롤링 상관계수 윈도우(거래일).
    """

    coin_price: str = Field(min_length=1)
    equity_price: str = Field(min_length=1)
    correlation_window_days: int = Field(ge=2)


class MacroCrossAssetParamsConfig(BaseConfig):
    """매크로 및 교차 자산 피처 파라미터 묶음 스키마.

    Attributes:
        us_treasury_spread (UsTreasurySpreadConfig): 미국 장단기 금리 스프레드 설정.
        us_kr_rate_difference (UsKrRateDifferenceConfig): 한미 금리차 설정.
        us_kr_market_lag (UsKrMarketLagConfig): 한미 증시 시차 전이 설정.
        coin_equity_correlation (CoinEquityCorrelationConfig): 크립토-증시 상관관계 설정.
    """

    us_treasury_spread: UsTreasurySpreadConfig
    us_kr_rate_difference: UsKrRateDifferenceConfig
    us_kr_market_lag: UsKrMarketLagConfig
    coin_equity_correlation: CoinEquityCorrelationConfig


class FuturesBasisConfig(BaseConfig):
    """선물-현물 베이시스 파라미터 스키마.

    Attributes:
        futures_price (str): 선물 가격 컬럼명.
        spot_price (str): 현물 가격 컬럼명.
    """

    futures_price: str = Field(min_length=1)
    spot_price: str = Field(min_length=1)


class FuturesIntradayRangeConfig(BaseConfig):
    """선물 일중 변동폭 파라미터 스키마.

    Attributes:
        high_price (str): 선물 고가 컬럼명.
        low_price (str): 선물 저가 컬럼명.
        open_price (str): 선물 시가 컬럼명.
    """

    high_price: str = Field(min_length=1)
    low_price: str = Field(min_length=1)
    open_price: str = Field(min_length=1)


class VolumeValueAnomalyConfig(BaseConfig):
    """거래량·거래대금 이상치 피처 파라미터 스키마.

    Attributes:
        equity_volume (str): 주식 지수 거래량 컬럼명.
        coin_value (str): 가상자산 거래대금 컬럼명.
        anomaly_window_days (int): 이상치 탐지 롤링 윈도우(거래일).
    """

    equity_volume: str = Field(min_length=1)
    coin_value: str = Field(min_length=1)
    anomaly_window_days: int = Field(ge=2)


class DerivativesVolumeParamsConfig(BaseConfig):
    """파생상품 및 거래량 피처 파라미터 묶음 스키마.

    Attributes:
        futures_basis (FuturesBasisConfig): 선물-현물 베이시스 설정.
        futures_intraday_range (FuturesIntradayRangeConfig): 선물 일중 변동폭 설정.
        volume_and_value_anomaly (VolumeValueAnomalyConfig): 거래량·거래대금 이상치 설정.
    """

    futures_basis: FuturesBasisConfig
    futures_intraday_range: FuturesIntradayRangeConfig
    volume_and_value_anomaly: VolumeValueAnomalyConfig


class CalendarSeasonalityParamsConfig(BaseConfig):
    """계절성 및 달력 피처 파라미터 스키마.

    Attributes:
        enable_cyclical_month_encoding (bool): 월별 사인/코사인 주기 인코딩 활성화 여부.
        period_end_threshold_days (int): 월말/분기말 판정 기준 일수.
    """

    enable_cyclical_month_encoding: bool = True
    period_end_threshold_days: int = Field(ge=1, le=15)


class TrendMomentumTaskConfig(BaseConfig):
    """TrendMomentum 피처 태스크 스키마.

    Attributes:
        task_name (Literal["TrendMomentum"]): Discriminated Union 태스크 판별자.
        enabled (bool): 태스크 활성화 여부.
        params (TrendMomentumParamsConfig): 중기 추세·모멘텀 파라미터.
    """

    task_name: Literal["TrendMomentum"]
    enabled: bool = True
    params: TrendMomentumParamsConfig


class VolatilityRiskTaskConfig(BaseConfig):
    """VolatilityRisk 피처 태스크 스키마.

    Attributes:
        task_name (Literal["VolatilityRisk"]): Discriminated Union 태스크 판별자.
        enabled (bool): 태스크 활성화 여부.
        params (VolatilityRiskParamsConfig): 변동성·리스크 레짐 파라미터.
    """

    task_name: Literal["VolatilityRisk"]
    enabled: bool = True
    params: VolatilityRiskParamsConfig


class MacroCrossAssetTaskConfig(BaseConfig):
    """MacroCrossAsset 피처 태스크 스키마.

    Attributes:
        task_name (Literal["MacroCrossAsset"]): Discriminated Union 태스크 판별자.
        enabled (bool): 태스크 활성화 여부.
        params (MacroCrossAssetParamsConfig): 매크로·교차 자산 파라미터.
    """

    task_name: Literal["MacroCrossAsset"]
    enabled: bool = True
    params: MacroCrossAssetParamsConfig


class DerivativesVolumeTaskConfig(BaseConfig):
    """DerivativesVolume 피처 태스크 스키마.

    Attributes:
        task_name (Literal["DerivativesVolume"]): Discriminated Union 태스크 판별자.
        enabled (bool): 태스크 활성화 여부.
        params (DerivativesVolumeParamsConfig): 파생상품·거래량 파라미터.
    """

    task_name: Literal["DerivativesVolume"]
    enabled: bool = True
    params: DerivativesVolumeParamsConfig


class CalendarSeasonalityTaskConfig(BaseConfig):
    """CalendarSeasonality 피처 태스크 스키마.

    Attributes:
        task_name (Literal["CalendarSeasonality"]): Discriminated Union 태스크 판별자.
        enabled (bool): 태스크 활성화 여부.
        params (CalendarSeasonalityParamsConfig): 계절성·달력 파라미터.
    """

    task_name: Literal["CalendarSeasonality"]
    enabled: bool = True
    params: CalendarSeasonalityParamsConfig


FeatureTaskConfig = Annotated[
    TrendMomentumTaskConfig
    | VolatilityRiskTaskConfig
    | MacroCrossAssetTaskConfig
    | DerivativesVolumeTaskConfig
    | CalendarSeasonalityTaskConfig,
    Field(discriminator="task_name"),
]


class FeatureConfig(BaseConfig):
    """configs/feature.yaml의 feature 섹션에 대응하는 통합 피처 정책 스키마.

    Attributes:
        target (TargetFeatureConfig): 학습 전용 예측 타겟 생성 정책.
        features (list[FeatureTaskConfig]): 학습·추론 공용 과거 기반 파생 피처 태스크 시퀀스.
    """

    target: TargetFeatureConfig
    features: list[FeatureTaskConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_unique_task_names(self) -> Self:
        """피처 태스크 시퀀스에 중복 task_name이 존재하지 않도록 검증한다."""
        # 1. task_name 중복 검사
        seen: set[str] = set()
        duplicates: list[str] = []
        for task in self.features:
            if task.task_name in seen:
                duplicates.append(task.task_name)
            seen.add(task.task_name)

        if duplicates:
            raise ValueError(f"중복된 피처 태스크가 존재합니다: {sorted(set(duplicates))}")
        return self


# ==============================================================================
# Internal Helper Functions
# ==============================================================================
def _validate_unique_min_days(days: list[int], field_name: str, *, min_days: int) -> None:
    """룩백 거래일 목록의 모든 원소가 최소 기간 이상이며 중복이 없음을 검증한다."""
    # 1. 최소 기간 조건 확인
    if any(day < min_days for day in days):
        raise ValueError(f"{field_name}의 모든 값은 {min_days} 이상이어야 합니다: {days}")

    # 2. 중복 값 차단
    if len(set(days)) != len(days):
        raise ValueError(f"{field_name}에 중복된 기간이 존재합니다: {days}")
