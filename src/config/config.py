"""도메인 계층형 YAML 설정을 탐색·병합·검증하는 무상태 설정 로더를 제공한다."""

import copy
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from src.common.exceptions import ConfigurationError
from src.config.schemas.config import ALLOWED_DOMAINS, ConfigManager

# ==============================================================================
# Constants & Configuration
# ==============================================================================
YAML_EXT: str = ".yaml"  # 표준 설정 파일 확장자
GLOBAL_KEY: str = "global"  # 전역 설정 파일명 및 최상위 네임스페이스 키


# ==============================================================================
# Public API Functions
# ==============================================================================
def load_config(
    env: str | None = None,
    domains: Sequence[str] | None = None,
    overrides: dict[str, Any] | None = None,
    config_dir: Path | str | None = None,
) -> ConfigManager:
    """YAML 설정 파일들을 탐색·병합·검증하여 불변 ConfigManager 인스턴스를 반환한다.

    캐싱을 수행하지 않는 무상태(Stateless) 로더이며, 호출 시점에 결정된
    실행 환경과 선택 도메인만 로드한 뒤 환경별 오버라이드와 런타임 오버라이드를
    순차 적용하고 Pydantic V2 스키마로 최종 검증한다.

    Args:
        env (str | None, optional): 실행 환경명 (예: "dev", "prod").
            None이면 OS 환경변수 APP_ENV, 미설정 또는 공백이면 "dev"를 사용한다.
        domains (Sequence[str] | None, optional): 로드할 도메인 목록.
            None이면 허용된 전체 도메인을 로드하고, 빈 시퀀스([])이면 global만 로드한다.
        overrides (dict[str, Any] | None, optional): 최우선 덮어쓰기 설정.
            점 표기법 키(예: {"global.logging.level": "DEBUG"})와 중첩 딕셔너리를 지원하며,
            활성 네임스페이스({"global"} | 선택 도메인) 하위 키만 허용한다.
        config_dir (Path | str | None, optional): 설정 루트 디렉토리 경로.
            None이면 OS 환경변수 APP_CONFIG_DIR, 없으면 pyproject.toml 기준 configs/를 탐색한다.

    Returns:
        ConfigManager: 스키마 검증이 완료된 불변 통합 설정 객체.

    Raises:
        ConfigurationError: 경로 탐색 실패, 필수 YAML 파일 미존재, 미허용 도메인,
            YAML 파싱·최상위 네임스페이스 오류, 형제 파일 키 충돌,
            잘못된 오버라이드 키·비활성 네임스페이스 지정, 스키마 검증 실패 시.
    """
    # 1. 설정 디렉토리, 실행 환경, 로드 대상 도메인 및 활성 네임스페이스 확정
    resolved_dir = _resolve_config_dir(config_dir)
    resolved_env = _resolve_env(env)
    selected_domains = _resolve_domains(domains)
    active_namespaces = {GLOBAL_KEY, *selected_domains}

    # 2. 필수 전역 설정(global.yaml) 로드 및 최상위 네임스페이스 검증
    merged_data = _load_yaml_file(
        resolved_dir / f"{GLOBAL_KEY}{YAML_EXT}",
        allowed_root_keys={GLOBAL_KEY},
    )

    # 3. 선택된 도메인 설정 탐색 및 엄격 병합(형제 파일 간 키·구조 충돌 차단)
    for domain in selected_domains:
        domain_data = _load_domain_configs(resolved_dir, domain)
        if domain_data:
            merged_data = _strict_merge_dicts(merged_data, domain_data, source_label=domain)

    # 4. 환경별 설정(env/{env}.yaml)에서 활성 네임스페이스만 추출해 덮어쓰기 병합
    env_overrides = _load_env_overrides(resolved_dir, resolved_env, active_namespaces)
    if env_overrides:
        merged_data = _deep_merge_override(merged_data, env_overrides)

    # 5. 런타임 오버라이드 정규화·범위 검증 및 최우선 덮어쓰기 병합
    if overrides is not None:
        normalized_overrides = _normalize_overrides(overrides, active_namespaces)
        if normalized_overrides:
            merged_data = _deep_merge_override(merged_data, normalized_overrides)

    # 6. 확정 환경명 주입 및 최종 Pydantic V2 스키마 검증
    merged_data["env"] = resolved_env
    return _validate_config_manager(merged_data)


# ==============================================================================
# Internal Helper Functions
# ==============================================================================
def _resolve_config_dir(config_dir: Path | str | None) -> Path:
    """우선순위 규칙에 따라 설정 루트 디렉토리 경로를 확정한다."""
    # 1. 우선순위(명시 인자 > OS 환경변수 > 프로젝트 루트 기준 configs/)에 따라 후보 경로 결정
    if config_dir is not None:
        if isinstance(config_dir, str):
            stripped_dir = config_dir.strip()
            if not stripped_dir:
                raise ConfigurationError("설정 디렉토리 경로(config_dir)는 빈 문자열일 수 없습니다.")
            candidate = Path(stripped_dir)
        elif isinstance(config_dir, Path):
            candidate = config_dir
        else:
            raise ConfigurationError(
                f"설정 디렉토리 경로(config_dir)는 Path 또는 str이어야 합니다: {type(config_dir).__name__}"
            )
    else:
        env_config_dir = os.getenv("APP_CONFIG_DIR")
        if env_config_dir is not None and env_config_dir.strip():
            candidate = Path(env_config_dir.strip())
        else:
            project_root = next(
                (
                    parent
                    for parent in Path(__file__).resolve().parents
                    if (parent / "pyproject.toml").is_file()
                ),
                None,
            )
            if project_root is None:
                raise ConfigurationError("프로젝트 루트(pyproject.toml)를 찾을 수 없습니다.")
            candidate = project_root / "configs"

    # 2. 확정된 경로가 실제 존재하는 디렉토리인지 검증
    if not candidate.is_dir():
        raise ConfigurationError(f"설정 디렉토리가 존재하지 않거나 디렉토리가 아닙니다: {candidate}")

    return candidate


def _resolve_env(env: str | None) -> str:
    """우선순위 규칙에 따라 실행 환경명을 확정하고 경로 안전성을 검증한다."""
    # 1. 우선순위(명시 인자 > OS 환경변수 APP_ENV > 기본값 "dev")에 따라 후보 환경명 결정
    if env is not None:
        if not isinstance(env, str) or not env.strip():
            raise ConfigurationError(
                f"실행 환경명(env)은 비어 있지 않은 문자열이어야 합니다: {env!r}"
            )
        resolved = env.strip()
    else:
        env_from_os = os.getenv("APP_ENV")
        if env_from_os is None or not env_from_os.strip():
            return "dev"
        resolved = env_from_os.strip()

    # 2. 경로 탐색(Path Traversal) 및 널 바이트 등 비정상 경로 세그먼트 차단
    if (
        "/" in resolved
        or "\\" in resolved
        or "\x00" in resolved
        or resolved in {".", ".."}
        or Path(resolved).name != resolved
    ):
        raise ConfigurationError(
            f"실행 환경명(env)은 경로 구분자가 없는 단일 환경명이어야 합니다: {resolved!r}"
        )

    return resolved


def _resolve_domains(domains: Sequence[str] | None) -> tuple[str, ...]:
    """로드 대상 도메인 목록을 검증하고 중복을 제거해 반환한다."""
    # 1. None 입력 시 허용된 전체 도메인 반환
    if domains is None:
        return ALLOWED_DOMAINS

    # 2. 단일 문자열 오입력 및 시퀀스가 아닌 타입 차단
    if isinstance(domains, (str, bytes)) or not isinstance(domains, Sequence):
        raise ConfigurationError(
            f"domains는 도메인명 시퀀스여야 합니다 (단일 문자열 불가): {type(domains).__name__}"
        )

    # 3. 허용 도메인 여부를 검증하고 입력 순서를 유지하며 중복 제거
    resolved: list[str] = []
    seen: set[str] = set()
    for domain in domains:
        if domain not in ALLOWED_DOMAINS:
            raise ConfigurationError(
                f"허용되지 않은 도메인입니다: '{domain}' (허용 목록: {ALLOWED_DOMAINS})"
            )
        if domain not in seen:
            seen.add(domain)
            resolved.append(domain)

    return tuple(resolved)


def _load_yaml_file(
    file_path: Path,
    allowed_root_keys: set[str],
) -> dict[str, Any]:
    """단일 YAML 파일을 안전하게 읽어 딕셔너리 구조와 최상위 네임스페이스를 검증한다."""
    # 1. 필수 설정 파일 존재 여부 확인
    if not file_path.exists():
        raise ConfigurationError(f"필수 설정 파일을 찾을 수 없습니다: {file_path}")

    # 2. UTF-8 인코딩으로 YAML 파싱 및 I/O·디코딩·구문 오류 래핑
    try:
        with file_path.open("r", encoding="utf-8") as file_obj:
            data = yaml.safe_load(file_obj)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise ConfigurationError(f"YAML 파일 로드 실패 ({file_path}): {e}") from e

    # 3. 빈 파일 처리 및 최상위 매핑(dict) 타입 검증
    if data is None:
        return {}

    if not isinstance(data, dict):
        raise ConfigurationError(
            f"YAML 최상위 구조는 딕셔너리(dict)여야 합니다 ({file_path}): {type(data).__name__}"
        )

    # 4. 허용된 최상위 네임스페이스 외 키 존재 여부 검증
    if data:
        unexpected_keys = set(data.keys()) - allowed_root_keys
        if unexpected_keys:
            sorted_keys = sorted(map(str, unexpected_keys))
            raise ConfigurationError(
                f"허용되지 않은 최상위 네임스페이스 키가 존재합니다 ({file_path}): {sorted_keys}"
            )

    return data


def _load_domain_configs(config_dir: Path, domain: str) -> dict[str, Any]:
    """단일 파일 또는 폴더 승격 구조의 도메인 YAML 설정을 로드해 엄격 병합한다."""
    # 1. 단일 파일과 폴더 승격 경로의 존재 여부 및 경로 타입 유효성 확인
    single_file = config_dir / f"{domain}{YAML_EXT}"
    domain_dir = config_dir / domain
    has_single_file = single_file.is_file()
    has_domain_dir = domain_dir.is_dir()

    if (single_file.exists() or single_file.is_symlink()) and not has_single_file:
        raise ConfigurationError(
            f"도메인 '{domain}' 설정 파일 경로가 일반 파일이 아니거나 깨진 심볼릭 링크입니다: {single_file}"
        )

    if (domain_dir.exists() or domain_dir.is_symlink()) and not has_domain_dir:
        raise ConfigurationError(
            f"도메인 '{domain}' 설정 폴더 경로가 디렉토리가 아니거나 깨진 심볼릭 링크입니다: {domain_dir}"
        )

    # 2. 단일 파일과 폴더 동시 존재 모호성 차단 및 미구축 도메인 처리
    if has_single_file and has_domain_dir:
        raise ConfigurationError(
            f"도메인 '{domain}' 설정은 단일 파일({single_file})과 "
            f"폴더({domain_dir})가 동시에 존재할 수 없습니다."
        )

    if not has_single_file and not has_domain_dir:
        return {}

    # 3. 단일 파일 구조이면 바로 로드하여 반환
    if has_single_file:
        return _load_yaml_file(single_file, allowed_root_keys={domain})

    # 4. 폴더 승격 구조이면 .yaml 파일을 경로 사전순으로 재귀 탐색해 엄격 병합
    merged_domain: dict[str, Any] = {}
    for yaml_path in sorted(domain_dir.rglob(f"*{YAML_EXT}")):
        file_data = _load_yaml_file(yaml_path, allowed_root_keys={domain})
        if file_data:
            merged_domain = _strict_merge_dicts(
                merged_domain,
                file_data,
                source_label=str(yaml_path),
            )

    return merged_domain


def _load_env_overrides(
    config_dir: Path,
    env: str,
    active_namespaces: set[str],
) -> dict[str, Any]:
    """환경별 설정 파일에서 활성 네임스페이스 섹션만 검증·추출한다."""
    # 1. 환경별 YAML 파일을 로드하고 허용된 전체 네임스페이스 기준으로 최상위 키 검증
    env_path = config_dir / "env" / f"{env}{YAML_EXT}"
    env_data = _load_yaml_file(
        env_path,
        allowed_root_keys={GLOBAL_KEY, *ALLOWED_DOMAINS},
    )

    # 2. 활성 네임스페이스에 해당하는 최상위 섹션만 필터링해 반환
    return {key: value for key, value in env_data.items() if key in active_namespaces}


def _strict_merge_dicts(
    base: dict[str, Any],
    incoming: dict[str, Any],
    source_label: str,
    path_prefix: str = "",
) -> dict[str, Any]:
    """두 딕셔너리를 키 충돌 없이 재귀적으로 엄격 병합한다."""
    # 1. 기준 딕셔너리 키를 순회하며 비충돌 키는 1회 복사, 공통 dict는 재귀 병합, 충돌 시 즉시 예외
    result: dict[str, Any] = {}
    for key, base_value in base.items():
        if key not in incoming:
            result[key] = copy.deepcopy(base_value)
            continue

        incoming_value = incoming[key]
        full_key = f"{path_prefix}.{key}" if path_prefix else str(key)
        if isinstance(base_value, dict) and isinstance(incoming_value, dict):
            result[key] = _strict_merge_dicts(base_value, incoming_value, source_label, full_key)
        else:
            raise ConfigurationError(
                f"설정 키 충돌이 발생했습니다 (source={source_label}, key='{full_key}').",
                key_name=full_key,
            )

    # 2. 기준 딕셔너리에 없는 신규 유입 키를 깊은 복사로 추가
    for key, incoming_value in incoming.items():
        if key not in base:
            result[key] = copy.deepcopy(incoming_value)

    return result


def _normalize_overrides(
    overrides: dict[str, Any],
    active_namespaces: set[str],
) -> dict[str, Any]:
    """점 표기법 키와 중첩 딕셔너리가 혼재된 오버라이드를 정규화하고 허용 범위를 검증한다."""
    # 1. 최상위 overrides 입력 타입 검증
    if not isinstance(overrides, dict):
        raise ConfigurationError(
            f"overrides는 딕셔너리(dict)여야 합니다: {type(overrides).__name__}"
        )

    # 2. 점 표기법 및 중첩 딕셔너리를 재귀 확장하며 키 형식·구조 충돌 검증
    def _expand(source: dict[str, Any], target: dict[str, Any], path_prefix: str = "") -> None:
        for raw_key, raw_value in source.items():
            # 키 타입 및 점 표기법 세그먼트 유효성 검증
            if not isinstance(raw_key, str) or not raw_key:
                raise ConfigurationError(
                    f"오버라이드 키는 비어 있지 않은 문자열이어야 합니다: {raw_key!r}"
                )

            segments = raw_key.split(".")
            if "" in segments or any(ch.isspace() for ch in raw_key):
                invalid_path = f"{path_prefix}.{raw_key}" if path_prefix else raw_key
                raise ConfigurationError(
                    f"유효하지 않은 오버라이드 키 형식입니다: '{invalid_path}'",
                    key_name=invalid_path,
                )

            # dict 값은 전체 세그먼트, 리프 값은 중간 세그먼트를 순회하며 중첩 dict 생성 및 충돌 차단
            is_dict_value = isinstance(raw_value, dict)
            branch_segments = segments if is_dict_value else segments[:-1]
            cursor = target
            current_path = path_prefix
            for seg in branch_segments:
                current_path = f"{current_path}.{seg}" if current_path else seg
                if seg not in cursor:
                    cursor[seg] = {}
                elif not isinstance(cursor[seg], dict):
                    raise ConfigurationError(
                        f"오버라이드 경로 구조 충돌이 발생했습니다: '{current_path}'",
                        key_name=current_path,
                    )
                cursor = cursor[seg]

            # 말단 반영 (dict는 재귀 확장, 리프 값은 충돌 검증 후 깊은 복사 격리)
            if is_dict_value:
                _expand(raw_value, cursor, current_path)
            else:
                leaf = segments[-1]
                leaf_path = f"{current_path}.{leaf}" if current_path else leaf
                if leaf in cursor and isinstance(cursor[leaf], dict):
                    raise ConfigurationError(
                        f"오버라이드 경로 구조 충돌이 발생했습니다: '{leaf_path}'",
                        key_name=leaf_path,
                    )
                cursor[leaf] = copy.deepcopy(raw_value)

    normalized: dict[str, Any] = {}
    _expand(overrides, normalized)

    # 3. 정규화된 최상위 키가 활성 네임스페이스에 속하는지 검증
    disallowed_namespaces = set(normalized.keys()) - active_namespaces
    if disallowed_namespaces:
        sorted_keys = sorted(disallowed_namespaces)
        raise ConfigurationError(
            f"허용되지 않거나 비활성화된 네임스페이스 오버라이드입니다: {sorted_keys}"
        )

    return normalized


def _deep_merge_override(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """기존 설정 딕셔너리 위에 오버라이드 딕셔너리를 재귀적으로 덮어쓰기 병합한다."""
    # 1. 기준 딕셔너리 키를 순회하며 비오버라이드 키는 1회 복사, 공통 dict는 재귀 병합, 그 외는 덮어쓰기
    result: dict[str, Any] = {}
    for key, base_value in base.items():
        if key not in override:
            result[key] = copy.deepcopy(base_value)
            continue

        override_value = override[key]
        if isinstance(base_value, dict) and isinstance(override_value, dict):
            result[key] = _deep_merge_override(base_value, override_value)
        else:
            result[key] = copy.deepcopy(override_value)

    # 2. 기준 딕셔너리에 없는 신규 오버라이드 키를 깊은 복사로 추가
    for key, override_value in override.items():
        if key not in base:
            result[key] = copy.deepcopy(override_value)

    return result


def _validate_config_manager(raw_data: dict[str, Any]) -> ConfigManager:
    """병합 완료된 원시 딕셔너리를 ConfigManager 스키마로 검증해 반환한다."""
    # Pydantic V2 스키마 검증 수행 및 검증 실패 시 원인 체이닝과 함께 ConfigurationError 래핑
    try:
        return ConfigManager.model_validate(raw_data)
    except ValidationError as e:
        raise ConfigurationError(f"설정 스키마 검증 실패: {e}") from e
