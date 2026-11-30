"""파이프라인 스키마 서브패키지 전반에서 공유하는 도메인 열거 타입 상수를 정의한다."""

from typing import Literal

# ==============================================================================
# Constants & Configuration
# ==============================================================================
AssetClass = Literal["market", "macro", "equity", "commodity", "derivatives"]  # 표준 5대 자산군 분류
Provider = Literal["KIS", "FRED", "ECOS", "UPBIT"]  # 외부 수집·변환 공급자 표준 대문자 식별자
ScheduleGroup = Literal["asia", "global"]  # Airflow 일일 배치 스케줄 그룹
