"""무상태 계층형 YAML 설정 로더(src.config.config) 단위 테스트."""

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

import src.config.config as config_module
from src.common.exceptions import ConfigurationError
from src.config import ConfigManager, load_config


# ==============================================================================
# Fixtures & Helpers
# ==============================================================================
def _write_yaml(file_path: Path, content: str) -> Path:
    """테스트용 UTF-8 YAML 파일을 생성한다."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return file_path


@pytest.fixture(autouse=True)
def clean_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """테스트 간 환경변수 오염 방지를 위해 APP_ENV 및 APP_CONFIG_DIR을 초기화한다."""
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("APP_CONFIG_DIR", raising=False)


@pytest.fixture
def sample_config_dir(tmp_path: Path) -> Path:
    """전역·단일 도메인·폴더 승격 도메인·환경별 설정을 포함한 임시 설정 디렉토리를 구성한다."""
    # 1. 전역 설정(global.yaml) 작성
    _write_yaml(
        tmp_path / "global.yaml",
        """
global:
  paths:
    data_root: data/raw
  logging:
    level: INFO
    filename: base.log
  seed: 42
  storage:
    s3_primary:
      type: s3
      region: ap-northeast-2
      bucket_name: aria-data
""",
    )

    # 2. 폴더 승격 도메인(pipeline/**/*.yaml) 및 무시 대상 .yml 작성
    _write_yaml(
        tmp_path / "pipeline" / "extractors" / "kis.yaml",
        """
pipeline:
  extractors:
    kis:
      timeout: 30
      symbols:
        - "005930"
        - "000660"
  mode:
    nested: true
""",
    )
    _write_yaml(
        tmp_path / "pipeline" / "loaders" / "s3.yaml",
        """
pipeline:
  loaders:
    s3:
      compression: zstd
      batch_size: 100
""",
    )
    _write_yaml(
        tmp_path / "pipeline" / "ignored_legacy.yml",
        "pipeline:\n  should_not_exist: true\n",
    )

    # 3. 단일 파일 도메인(feature.yaml) 작성
    _write_yaml(
        tmp_path / "feature.yaml",
        """
feature:
  rolling_windows:
    - 5
    - 20
  normalize: true
""",
    )

    # 4. 환경별 설정(env/dev.yaml, env/prod.yaml) 작성
    _write_yaml(
        tmp_path / "env" / "dev.yaml",
        """
global:
  logging:
    level: DEBUG
  seed: 100
pipeline:
  loaders:
    s3:
      batch_size: 10
feature:
  normalize: false
""",
    )
    _write_yaml(
        tmp_path / "env" / "prod.yaml",
        """
global:
  logging:
    level: WARNING
pipeline:
  loaders:
    s3:
      batch_size: 1000
""",
    )

    return tmp_path


# ==============================================================================
# Normal Cases
# ==============================================================================
def test_load_config_merge_priority_and_override_type_replacement(
    sample_config_dir: Path,
) -> None:
    """global·단일/폴더 도메인·env·overrides 병합 우선순위와 dict/스칼라 교체를 검증한다."""
    # Arrange: 점 표기법·중첩 딕셔너리 혼재 및 dict <-> 비-dict 교체 포함 오버라이드 준비
    overrides: dict[str, Any] = {
        "global.logging.level": "ERROR",
        "global": {
            "logging": {"filename": "override.log"},
            "seed": 777,
        },
        "pipeline.extractors.kis.symbols": ["035420"],
        "pipeline": {
            "loaders.s3.batch_size": 50,
            "mode": "fast_scalar",
        },
    }

    # Act: 전체 도메인 설정 로드
    cfg = load_config(env="dev", overrides=overrides, config_dir=sample_config_dir)

    # Assert: 우선순위(overrides > env > base), .yml 무시, dict->스칼라 교체, 미구축 도메인 None 확인
    assert isinstance(cfg, ConfigManager)
    assert cfg.env == "dev"
    assert cfg.global_config.logging.level == "ERROR"
    assert cfg.global_config.logging.filename == "override.log"
    assert cfg.global_config.seed == 777
    assert cfg.global_config.paths.data_root == Path("data/raw")
    assert cfg.pipeline == {
        "extractors": {"kis": {"timeout": 30, "symbols": ["035420"]}},
        "loaders": {"s3": {"compression": "zstd", "batch_size": 50}},
        "mode": "fast_scalar",
    }
    assert cfg.feature == {"rolling_windows": [5, 20], "normalize": False}
    assert cfg.dataset is None
    assert cfg.model is None


def test_load_config_env_and_config_dir_resolution_priority(
    sample_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """env와 config_dir 우선순위(명시 인자 > OS 환경변수 > 기본 탐색) 및 str 경로 수용을 검증한다."""
    # Arrange: OS 환경변수 기반 설정과 pyproject.toml 자동 탐색용 임시 프로젝트 루트 준비
    monkeypatch.setenv("APP_ENV", "  prod  ")
    monkeypatch.setenv("APP_CONFIG_DIR", f"  {sample_config_dir}  ")

    project_root = tmp_path / "fake_project"
    (project_root / "src" / "config").mkdir(parents=True)
    (project_root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    _write_yaml(project_root / "configs" / "global.yaml", "global:\n  seed: 99\n")
    _write_yaml(project_root / "configs" / "env" / "dev.yaml", "{}\n")
    fake_module_file = project_root / "src" / "config" / "config.py"
    fake_module_file.touch()

    # Act: 1) 환경변수 우선 로드, 2) 명시 인자(str 경로) 우선 로드, 3) pyproject.toml 자동 탐색 로드
    cfg_from_env = load_config()
    cfg_from_args = load_config(env=" dev ", config_dir=str(sample_config_dir))

    monkeypatch.delenv("APP_CONFIG_DIR", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setattr(config_module, "__file__", str(fake_module_file))
    cfg_auto = load_config(domains=[])

    # Assert: 각 우선순위 규칙 및 기본 환경("dev") 폴백 확인
    assert cfg_from_env.env == "prod"
    assert cfg_from_env.global_config.logging.level == "WARNING"
    assert cfg_from_args.env == "dev"
    assert cfg_from_args.global_config.logging.level == "DEBUG"
    assert cfg_auto.env == "dev"
    assert cfg_auto.global_config.seed == 99


def test_load_config_domain_selection_dedup_and_stateless_reload(
    sample_config_dir: Path,
) -> None:
    """선택 도메인 로드(미선택 env 섹션 제외), 중복 도메인 제거, 무상태(비캐시) 재로드를 검증한다."""
    # Arrange / Act: 중복 도메인으로 1차 로드 후 env 파일 수정하여 2차 로드
    cfg1 = load_config(env="dev", domains=["pipeline", "pipeline"], config_dir=sample_config_dir)
    _write_yaml(sample_config_dir / "env" / "dev.yaml", "global:\n  seed: 2026\n")
    cfg2 = load_config(env="dev", domains=["pipeline"], config_dir=sample_config_dir)

    # Assert: 미선택 도메인(feature) 제외 및 캐시 없는 최신 값 반영 확인
    assert cfg1.pipeline is not None
    assert cfg1.feature is None
    assert cfg1 is not cfg2
    assert cfg2.global_config.seed == 2026


# ==============================================================================
# Boundary & Immutability Cases
# ==============================================================================
def test_load_config_boundary_global_only_empty_files_and_input_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """domains=[], 빈/주석 YAML, .yml 전용 폴더, 공백 APP_ENV 폴백, overrides 원본 비변경을 검증한다."""
    # Arrange: 최소 전역 설정 + 빈 파일 + .yml 전용 폴더 + 공백 APP_ENV 준비
    _write_yaml(tmp_path / "global.yaml", "global: {}\n")
    _write_yaml(tmp_path / "env" / "dev.yaml", "# comment only\n")
    _write_yaml(tmp_path / "feature.yaml", "")
    _write_yaml(tmp_path / "pipeline" / "legacy.yml", "pipeline:\n  ignored: 1\n")
    monkeypatch.setenv("APP_ENV", "   ")

    original_overrides: dict[str, Any] = {
        "global": {"storage": {"lake": {"type": "s3", "region": "ap-northeast-2", "bucket_name": "b", "partition_cols": ["dt"]}}}
    }
    snapshot = copy.deepcopy(original_overrides)

    # Act: global 단독 로드(빈 overrides) 및 전체 도메인 로드(중첩 리스트 포함 overrides)
    cfg_global_only = load_config(domains=[], overrides={}, config_dir=tmp_path)
    cfg_with_override = load_config(overrides=original_overrides, config_dir=tmp_path)

    # Assert: 폴백·빈 파일·.yml 무시·입력 원본 비변경 및 사후 변조 격리 확인
    assert original_overrides == snapshot
    original_overrides["global"]["storage"]["lake"]["partition_cols"].append("MUTATED")
    assert cfg_global_only.env == "dev"
    assert cfg_global_only.global_config.seed == 42
    assert (cfg_global_only.pipeline, cfg_global_only.feature) == (None, None)
    assert (cfg_with_override.pipeline, cfg_with_override.feature) == (None, None)
    assert cfg_with_override.global_config.storage["lake"].partition_cols == ["dt"]


# ==============================================================================
# Exception Cases
# ==============================================================================
def test_load_config_config_dir_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """config_dir 미존재·파일 경로·공백 문자열·비정상 타입·pyproject.toml 미탐색 시 ConfigurationError를 검증한다."""
    # Arrange: 디렉토리가 아닌 파일 및 pyproject.toml 없는 격리 경로 준비
    plain_file = tmp_path / "not_a_dir.txt"
    plain_file.write_text("hello", encoding="utf-8")
    orphan_file = tmp_path / "orphan" / "config.py"
    orphan_file.parent.mkdir()
    orphan_file.touch()

    # Act / Assert: 각 경로 해석 실패 분기가 ConfigurationError를 발생시키는지 확인
    with pytest.raises(ConfigurationError):
        load_config(config_dir=tmp_path / "missing")
    with pytest.raises(ConfigurationError):
        load_config(config_dir=plain_file)
    with pytest.raises(ConfigurationError):
        load_config(config_dir="   ")
    with pytest.raises(ConfigurationError):
        load_config(config_dir=123)  # type: ignore[arg-type]

    monkeypatch.setattr(config_module, "__file__", str(orphan_file))
    with pytest.raises(ConfigurationError):
        load_config()


def test_load_config_env_and_domain_argument_errors(sample_config_dir: Path) -> None:
    """공백 env, str 타입 domains, 미허용 도메인, 단일 파일+폴더 동시 존재 시 ConfigurationError를 검증한다."""
    # Arrange: pipeline.yaml을 추가해 기존 pipeline/ 폴더와 공존 충돌 유발
    _write_yaml(sample_config_dir / "pipeline.yaml", "pipeline:\n  dup: true\n")

    # Act / Assert: 각 인자·구조 오류 분기 검증
    with pytest.raises(ConfigurationError):
        load_config(env="   ", config_dir=sample_config_dir)
    with pytest.raises(ConfigurationError):
        load_config(domains="pipeline", config_dir=sample_config_dir)
    with pytest.raises(ConfigurationError):
        load_config(domains=["unknown_domain"], config_dir=sample_config_dir)
    with pytest.raises(ConfigurationError):
        load_config(domains=["pipeline"], config_dir=sample_config_dir)


def test_load_config_yaml_io_encoding_parse_and_namespace_errors(
    sample_config_dir: Path,
    tmp_path: Path,
) -> None:
    """파일 부재, OSError(디렉토리 열기), UnicodeDecodeError, YAMLError, 비-dict 루트, 네임스페이스 불일치를 검증한다."""
    # Arrange: global.yaml 미존재 디렉토리 및 global.yaml이 디렉토리(IsADirectoryError)인 경우 준비
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    dir_as_file = tmp_path / "dir_as_global"
    (dir_as_file / "global.yaml").mkdir(parents=True)

    # Act / Assert: 1) 필수 global.yaml 및 env 파일 미존재
    with pytest.raises(ConfigurationError):
        load_config(config_dir=empty_dir)
    with pytest.raises(ConfigurationError):
        load_config(env="staging", config_dir=sample_config_dir)

    # Act / Assert: 2) 모킹 없는 실제 OSError(IsADirectoryError) 원인 체이닝
    with pytest.raises(ConfigurationError) as exc_os:
        load_config(config_dir=dir_as_file)
    assert isinstance(exc_os.value.__cause__, OSError)

    # Act / Assert: 3) 잘못된 UTF-8 바이트(UnicodeDecodeError) 및 YAML 문법 오류(YAMLError) 체이닝
    (sample_config_dir / "feature.yaml").write_bytes(b"\xff\xfe\x80\x81")
    with pytest.raises(ConfigurationError) as exc_unicode:
        load_config(domains=["feature"], config_dir=sample_config_dir)
    assert isinstance(exc_unicode.value.__cause__, UnicodeDecodeError)

    _write_yaml(sample_config_dir / "feature.yaml", "feature:\n  broken: [1, 2\n")
    with pytest.raises(ConfigurationError) as exc_yaml:
        load_config(domains=["feature"], config_dir=sample_config_dir)
    assert isinstance(exc_yaml.value.__cause__, yaml.YAMLError)

    # Act / Assert: 4) 비-dict 루트 및 최상위 네임스페이스 불일치(도메인/env 파일)
    _write_yaml(sample_config_dir / "feature.yaml", "- item1\n- item2\n")
    with pytest.raises(ConfigurationError):
        load_config(domains=["feature"], config_dir=sample_config_dir)

    _write_yaml(sample_config_dir / "feature.yaml", "wrong_root:\n  a: 1\n")
    with pytest.raises(ConfigurationError):
        load_config(domains=["feature"], config_dir=sample_config_dir)

    _write_yaml(sample_config_dir / "env" / "dev.yaml", "env: prod\nglobal:\n  seed: 1\n")
    with pytest.raises(ConfigurationError):
        load_config(domains=[], config_dir=sample_config_dir)


def test_load_config_sibling_domain_file_collisions(sample_config_dir: Path) -> None:
    """폴더 승격 도메인의 형제 파일 간 말단 키 중복과 dict/비-dict 구조 충돌을 검증한다."""
    # Arrange: 1) 말단 키 중복 파일 작성
    dup_file = _write_yaml(
        sample_config_dir / "pipeline" / "extractors" / "kis_dup.yaml",
        "pipeline:\n  extractors:\n    kis:\n      timeout: 60\n",
    )

    # Act / Assert: 말단 키 충돌 경로 명시 확인 후 파일 제거
    with pytest.raises(ConfigurationError) as exc_leaf:
        load_config(domains=["pipeline"], config_dir=sample_config_dir)
    assert "pipeline.extractors.kis.timeout" in str(exc_leaf.value)
    dup_file.unlink()

    # Arrange: 2) dict와 스칼라 구조 충돌 파일 작성
    _write_yaml(
        sample_config_dir / "pipeline" / "extractors" / "kis_struct.yaml",
        'pipeline:\n  extractors: "invalid_scalar"\n',
    )

    # Act / Assert: 구조 충돌 경로 명시 확인
    with pytest.raises(ConfigurationError) as exc_struct:
        load_config(domains=["pipeline"], config_dir=sample_config_dir)
    assert "pipeline.extractors" in str(exc_struct.value)


@pytest.mark.parametrize("bad_overrides", [["global.seed"], []])
def test_load_config_non_dict_overrides_raise(
    sample_config_dir: Path,
    bad_overrides: Any,
) -> None:
    """overrides가 dict가 아닌 경우(truthy/falsy 대표 동등 클래스) ConfigurationError를 검증한다."""
    # Arrange / Act / Assert: 비-dict overrides 유입 차단 확인
    with pytest.raises(ConfigurationError):
        load_config(
            env="dev",
            domains=["pipeline"],
            overrides=bad_overrides,
            config_dir=sample_config_dir,
        )


@pytest.mark.parametrize(
    "invalid_overrides",
    [
        {123: "non-str-root"},
        {"global": {456: "non-str-nested"}},
        {"": 1},
        {"global..seed": 1},
        {"global. logging.level": "DEBUG"},
        {"global.logging": "scalar", "global.logging.level": "DEBUG"},
        {"global.logging.level": "DEBUG", "global.logging": "scalar"},
        {"global": {"logging": {"level": "DEBUG"}}, "global.logging": {"level": {"nested": 1}}},
        {"env": "prod"},
        {"feature.normalize": True},
    ],
)
def test_load_config_invalid_overrides_raise(
    sample_config_dir: Path,
    invalid_overrides: dict[Any, Any],
) -> None:
    """오버라이드 키 형식 오류, 경로 구조 충돌, 예약어('env') 및 비활성 도메인 유입을 검증한다."""
    # Arrange / Act / Assert: 각 고유 분기별 ConfigurationError 발생 확인
    with pytest.raises(ConfigurationError):
        load_config(
            env="dev",
            domains=["pipeline"],
            overrides=invalid_overrides,
            config_dir=sample_config_dir,
        )


def test_load_config_wraps_pydantic_validation_error(sample_config_dir: Path) -> None:
    """최종 Pydantic ValidationError가 원인 체이닝과 함께 ConfigurationError로 래핑되는지 검증한다."""
    # Arrange / Act / Assert: 1) 잘못된 필드 값 오버라이드 시 ValidationError 체이닝 확인
    with pytest.raises(ConfigurationError) as exc_level:
        load_config(
            env="dev",
            domains=[],
            overrides={"global.logging.level": "INVALID_LEVEL"},
            config_dir=sample_config_dir,
        )
    assert isinstance(exc_level.value.__cause__, ValidationError)

    # Arrange / Act / Assert: 2) 빈 global.yaml로 필수 global 섹션 누락 시 ValidationError 체이닝 확인
    _write_yaml(sample_config_dir / "global.yaml", "")
    _write_yaml(sample_config_dir / "env" / "dev.yaml", "{}\n")
    with pytest.raises(ConfigurationError) as exc_missing:
        load_config(env="dev", domains=[], config_dir=sample_config_dir)
    assert isinstance(exc_missing.value.__cause__, ValidationError)
