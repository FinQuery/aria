"""Gold 전처리 정책(configs/pipeline/preprocessing.yaml)의 Pydantic V2 스키마를 정의한다."""

from typing import Self

from pydantic import Field, model_validator

from src.config.schemas.base import BaseConfig


# ==============================================================================
# Public API Classes
# ==============================================================================
class GapThresholdsConfig(BaseConfig):
    """결측 진단 및 보간 라우팅 공용 구간 임계 비율 스키마.

    Attributes:
        short_ratio (float): 단기 결측 구간 상한 비율.
        medium_ratio (float): 중기 결측 구간 상한 비율.
    """

    short_ratio: float = Field(gt=0.0, lt=1.0)
    medium_ratio: float = Field(gt=0.0, lt=1.0)

    @model_validator(mode="after")
    def _validate_threshold_order(self) -> Self:
        """단기 임계 비율이 중기 임계 비율보다 작음을 검증한다."""
        # 1. short_ratio < medium_ratio 불변식 확인
        if self.short_ratio >= self.medium_ratio:
            raise ValueError(
                f"gap_thresholds.short_ratio({self.short_ratio})는 "
                f"medium_ratio({self.medium_ratio})보다 작아야 합니다."
            )
        return self


class MissingValueDiagnosisConfig(BaseConfig):
    """결측치 진단 파라미터 스키마.

    Attributes:
        lookback_window_size (int): 진단 기준 슬라이딩 윈도우 크기(거래일).
        co_missing_threshold_ratio (float): 동시 결측(휴장일 등) 판정 임계 비율.
    """

    lookback_window_size: int = Field(ge=1)
    co_missing_threshold_ratio: float = Field(gt=0.0, le=1.0)


class MovingAverageImputationConfig(BaseConfig):
    """이동평균 평균 회귀 기반 결측 보간 파라미터 스키마.

    Attributes:
        rolling_window (int): 이동평균 계산 룩백 윈도우 크기(거래일).
        reversion_speed (float): 평균 회귀 강도 파라미터 (0 < reversion_speed <= 1).
    """

    rolling_window: int = Field(ge=1)
    reversion_speed: float = Field(gt=0.0, le=1.0)


class KalmanImputationConfig(BaseConfig):
    """칼만 필터 기반 결측 보간 파라미터 스키마.

    Attributes:
        transition_covariance (float): 상태 전이 공분산(Q).
        observation_covariance (float): 관측 잡음 공분산(R).
    """

    transition_covariance: float = Field(gt=0.0)
    observation_covariance: float = Field(gt=0.0)


class MissingValueImputationConfig(BaseConfig):
    """결측치 보간 전략별 파라미터 묶음 스키마.

    Attributes:
        moving_average (MovingAverageImputationConfig): 이동평균 보간 설정.
        kalman (KalmanImputationConfig): 칼만 필터 보간 설정.
    """

    moving_average: MovingAverageImputationConfig
    kalman: KalmanImputationConfig


class IQRParamsConfig(BaseConfig):
    """IQR 이상치 진단 파라미터 스키마.

    Attributes:
        multiplier (float): IQR 승수.
    """

    multiplier: float = Field(gt=0.0)


class ZScoreParamsConfig(BaseConfig):
    """Z-Score 이상치 진단 파라미터 스키마.

    Attributes:
        threshold (float): 표준편차 배수 임계값.
    """

    threshold: float = Field(gt=0.0)


class IsolationForestParamsConfig(BaseConfig):
    """Isolation Forest 이상치 진단 파라미터 스키마.

    Attributes:
        contamination (float): 예상 이상치 비율 (0 < contamination <= 0.5).
        random_state (int | None): 난수 시드 (None이면 ConfigManager 검증 시 global.seed 자동 상속).
    """

    contamination: float = Field(gt=0.0, le=0.5)
    random_state: int | None = Field(default=None, ge=0, le=2**32 - 1)


class OutlierDiagnosisConfig(BaseConfig):
    """이상치 진단 알고리즘별 파라미터 묶음 스키마.

    Attributes:
        iqr (IQRParamsConfig): IQR 설정.
        zscore (ZScoreParamsConfig): Z-Score 설정.
        isolation_forest (IsolationForestParamsConfig): Isolation Forest 설정.
    """

    iqr: IQRParamsConfig
    zscore: ZScoreParamsConfig
    isolation_forest: IsolationForestParamsConfig


class ClippingParamsConfig(BaseConfig):
    """이상치 클리핑 정제 파라미터 스키마.

    Attributes:
        multiplier (float): 클리핑 경계 승수.
    """

    multiplier: float = Field(gt=0.0)


class OutlierRefinementConfig(BaseConfig):
    """이상치 정제 전략별 파라미터 묶음 스키마.

    Attributes:
        clipping (ClippingParamsConfig): 상하한 클리핑 설정.
    """

    clipping: ClippingParamsConfig


class PreprocessingConfig(BaseConfig):
    """Gold 레이어 데이터 진단·기본 전처리 통합 정책 스키마.

    Attributes:
        gap_thresholds (GapThresholdsConfig): 진단·보간 공용 결측 임계 비율.
        missing_value_diagnosis (MissingValueDiagnosisConfig): 결측 진단 설정.
        missing_value_imputation (MissingValueImputationConfig): 결측 보간 설정.
        outlier_diagnosis (OutlierDiagnosisConfig): 이상치 진단 설정.
        outlier_refinement (OutlierRefinementConfig): 이상치 정제 설정.
    """

    gap_thresholds: GapThresholdsConfig
    missing_value_diagnosis: MissingValueDiagnosisConfig
    missing_value_imputation: MissingValueImputationConfig
    outlier_diagnosis: OutlierDiagnosisConfig
    outlier_refinement: OutlierRefinementConfig

    def with_default_seed(self, seed: int) -> Self:
        """Isolation Forest random_state가 미지정(None)이면 전역 시드를 상속한 복사본을 반환한다.

        Args:
            seed (int): 상위 전역 설정(global.seed)에서 전달된 기본 난수 시드.

        Returns:
            Self: 시드가 이미 명시되어 있으면 자기 자신, 미지정이면 시드가 주입된 불변 복사본.
        """
        # 1. 명시적 random_state가 이미 설정되어 있으면 원본 그대로 반환
        iso_forest = self.outlier_diagnosis.isolation_forest
        if iso_forest.random_state is not None:
            return self

        # 2. 하위 불변 모델 계층을 model_copy로 재조립해 기본 시드 주입
        updated_iso = iso_forest.model_copy(update={"random_state": seed})
        updated_outlier_diag = self.outlier_diagnosis.model_copy(
            update={"isolation_forest": updated_iso}
        )
        return self.model_copy(update={"outlier_diagnosis": updated_outlier_diag})
