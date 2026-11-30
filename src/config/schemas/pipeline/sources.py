"""외부 수집 소스(configs/pipeline/sources/*.yaml)의 Pydantic V2 스키마를 정의한다."""

from datetime import datetime
from typing import Any, Self

from pydantic import Field, model_validator

from src.config.schemas.base import BaseConfig
from src.config.schemas.pipeline.types import AssetClass, Provider, ScheduleGroup


# ==============================================================================
# Public API Classes
# ==============================================================================
class SourceCatalogConfig(BaseConfig):
    """외부 수집 엔드포인트가 참조하는 메타데이터 CSV 카탈로그 바인딩 스키마.

    Attributes:
        file (str): 수집 대상 카탈로그 CSV 파일의 프로젝트 루트 기준 상대 경로.
        filter (dict[str, str | list[str]]): CSV 행 필터링 조건 매핑.
        master_file (str | None): 순수 도메인 마스터 CSV 경로(vendor_symbols.csv 분리 시 참조 검증용).
        master_key_column (str | None): 순수 도메인 마스터 CSV의 PK 컬럼명(예: symbol, series_id).
        canonical_key_column (str | None): 카탈로그 CSV에서 마스터 PK를 참조하는 FK 컬럼명.
        job_id_column (str | None): 수집 작업 ID 컬럼명(미지정 시 엔드포인트·티커 기반 생성).
        schedule_group_column (str | None): 행별 스케줄 그룹(asia/global) 컬럼명.
        enabled_column (str | None): 행별 활성화 여부(true/false) 컬럼명.
        param_columns (dict[str, str]): API 파라미터명 → CSV(또는 조인된 exchanges.csv) 컬럼명 매핑.
        exchanges_file (str | None): 거래소 참조 마스터 CSV 경로.
        exchange_column (str | None): 거래소 조인 키 컬럼명.
    """

    file: str = Field(min_length=1)
    filter: dict[str, str | list[str]] = Field(default_factory=dict)
    master_file: str | None = Field(default=None, min_length=1)
    master_key_column: str | None = Field(default=None, min_length=1)
    canonical_key_column: str | None = Field(default=None, min_length=1)
    job_id_column: str | None = Field(default=None, min_length=1)
    schedule_group_column: str | None = Field(default=None, min_length=1)
    enabled_column: str | None = Field(default=None, min_length=1)
    param_columns: dict[str, str] = Field(min_length=1)
    exchanges_file: str | None = Field(default=None, min_length=1)
    exchange_column: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _validate_catalog_consistency(self) -> Self:
        """거래소·마스터 참조 짝과 필터·파라미터 매핑 값의 유효성을 검증한다."""
        # 1. param_columns의 키·값 공백 문자열 차단
        for api_param, csv_col in self.param_columns.items():
            if not api_param.strip() or not csv_col.strip():
                raise ValueError(
                    f"catalog.param_columns의 키와 값은 비어 있을 수 없습니다: {api_param!r} -> {csv_col!r}"
                )

        # 2. filter 조건 키·값 유효성 확인 (빈 문자열 또는 빈 목록 차단)
        for col_name, condition in self.filter.items():
            if not col_name.strip():
                raise ValueError("catalog.filter의 컬럼명은 비어 있을 수 없습니다.")
            if isinstance(condition, str):
                if not condition.strip():
                    raise ValueError(f"catalog.filter['{col_name}'] 값은 비어 있을 수 없습니다.")
            elif not condition or any(not item.strip() for item in condition):
                raise ValueError(
                    f"catalog.filter['{col_name}'] 목록은 비어 있지 않은 문자열 원소를 포함해야 합니다."
                )

        # 3. 순수 마스터 FK 바인딩 3종(master_file, master_key_column, canonical_key_column) 일괄 지정 확인
        master_fields = (self.master_file, self.master_key_column, self.canonical_key_column)
        if any(master_fields) and not all(master_fields):
            raise ValueError(
                "catalog.master_file, master_key_column, canonical_key_column은 함께 지정되어야 합니다."
            )

        # 4. exchanges_file ↔ exchange_column 양방향 일괄 지정 확인
        if bool(self.exchanges_file) != bool(self.exchange_column):
            raise ValueError("catalog.exchanges_file과 exchange_column은 반드시 함께 지정되어야 합니다.")

        return self


class SourceEndpointConfig(BaseConfig):
    """외부 API 수집 엔드포인트 규격(How) 스키마.

    Attributes:
        enabled (bool): 엔드포인트 수집 활성화 여부.
        asset_class (AssetClass): 소속 표준 자산군.
        provider (Provider): 외부 데이터 공급자 (대문자 표준 식별자).
        schema_id (str): configs/pipeline/schemas.yaml의 정규화 스키마 ID.
        description (str): 엔드포인트 설명.
        path (str): API 상대 경로.
        tr_id (str | None): KIS 등 트랜잭션 ID.
        domain (str | None): 공급자 내 세부 API 도메인.
        chunk_size (int): 단일 요청 최대 조회 단위.
        base_date (str): 백필 기준 시작일 (YYYYMMDD).
        schedule_group (ScheduleGroup | None): 엔드포인트 고정 스케줄 그룹(CSV 행별 컬럼 미사용 시).
        catalog (SourceCatalogConfig): 메타데이터 CSV 카탈로그 바인딩 정보.
        params (dict[str, Any]): API 고정/템플릿 쿼리 파라미터.
    """

    enabled: bool = True
    asset_class: AssetClass
    provider: Provider
    schema_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    path: str = Field(min_length=1)
    tr_id: str | None = Field(default=None, min_length=1)
    domain: str | None = Field(default=None, min_length=1)
    chunk_size: int = Field(ge=1)
    base_date: str = Field(pattern=r"^\d{8}$")
    schedule_group: ScheduleGroup | None = None
    catalog: SourceCatalogConfig
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_endpoint_contract(self) -> Self:
        """기준일 달력 유효성과 스케줄 그룹 결정 경로를 검증한다."""
        # 1. base_date 실제 달력 날짜 유효성 확인
        try:
            datetime.strptime(self.base_date, "%Y%m%d")
        except ValueError as exc:
            raise ValueError(f"유효하지 않은 base_date(YYYYMMDD)입니다: '{self.base_date}'") from exc

        # 2. 스케줄 그룹은 엔드포인트 고정값 또는 CSV 행별 컬럼 중 최소 하나가 존재해야 함
        if self.schedule_group is None and self.catalog.schedule_group_column is None:
            raise ValueError(
                "schedule_group 또는 catalog.schedule_group_column 중 하나는 반드시 지정해야 합니다."
            )

        return self
