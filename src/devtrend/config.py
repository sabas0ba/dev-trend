"""設定ファイル (TOML) の読み込み。docs/spec.md の「設定ファイル」に対応する。

未知のキーは誤記を見逃さないために拒否する。値の型も検査し、既定値は仕様の表と同じにする。
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from devtrend.render import OUTPUT_FILES


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class TargetsConfig:
    owners: tuple[str, ...] = ()
    repos: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    local: tuple[str, ...] = ()


@dataclass(frozen=True)
class RangeConfig:
    weeks: int = 8


@dataclass(frozen=True)
class SnapshotConfig:
    enabled: bool = False
    keep_weeks: int = 52


@dataclass(frozen=True)
class SummaryConfig:
    language: str = "ja"
    max_chars: int = 200
    disable_for: tuple[str, ...] = ()


@dataclass(frozen=True)
class OutputConfig:
    formats: tuple[str, ...] = tuple(OUTPUT_FILES)
    publish_local: bool = False


@dataclass(frozen=True)
class Config:
    targets: TargetsConfig = field(default_factory=TargetsConfig)
    range: RangeConfig = field(default_factory=RangeConfig)
    snapshot: SnapshotConfig = field(default_factory=SnapshotConfig)
    summary: SummaryConfig = field(default_factory=SummaryConfig)
    output: OutputConfig = field(default_factory=OutputConfig)


_SECTIONS: Final = ("targets", "range", "snapshot", "summary", "output")


def _section(data: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, Mapping):
        raise ConfigError(f"[{name}] はテーブルが必要")
    return value


def _check_keys(section: Mapping[str, Any], name: str, allowed: tuple[str, ...]) -> None:
    unknown = sorted(set(section) - set(allowed))
    if unknown:
        raise ConfigError(f"[{name}] に未知のキー: {', '.join(unknown)}")


def _str_list(section: Mapping[str, Any], name: str, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"[{name}] {key} は文字列の配列が必要")
    return tuple(value)


def _int(section: Mapping[str, Any], name: str, key: str, default: int, minimum: int = 1) -> int:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"[{name}] {key} は {minimum} 以上の整数が必要")
    return value


def _bool(section: Mapping[str, Any], name: str, key: str, default: bool) -> bool:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(f"[{name}] {key} は真偽値が必要")
    return value


def _str(section: Mapping[str, Any], name: str, key: str, default: str) -> str:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or not value:
        raise ConfigError(f"[{name}] {key} は空でない文字列が必要")
    return value


def config_from_dict(data: Mapping[str, Any]) -> Config:
    unknown = sorted(set(data) - set(_SECTIONS))
    if unknown:
        raise ConfigError(f"未知のセクション: {', '.join(unknown)}")

    targets = _section(data, "targets")
    _check_keys(targets, "targets", ("owners", "repos", "exclude", "local"))
    range_ = _section(data, "range")
    _check_keys(range_, "range", ("weeks",))
    snapshot = _section(data, "snapshot")
    _check_keys(snapshot, "snapshot", ("enabled", "keep_weeks"))
    summary = _section(data, "summary")
    _check_keys(summary, "summary", ("language", "max_chars", "disable_for"))
    output = _section(data, "output")
    _check_keys(output, "output", ("formats", "publish_local"))

    formats = _str_list(output, "output", "formats", tuple(OUTPUT_FILES))
    for name in formats:
        if name not in OUTPUT_FILES:
            raise ConfigError(f"[output] formats に未知の形式: {name!r}")
    for key in ("repos", "exclude"):
        for repo in _str_list(targets, "targets", key, ()):
            if repo.count("/") != 1 or not all(repo.split("/")):
                raise ConfigError(f"[targets] {key} は owner/name 形式が必要: {repo!r}")

    return Config(
        targets=TargetsConfig(
            owners=_str_list(targets, "targets", "owners", ()),
            repos=_str_list(targets, "targets", "repos", ()),
            exclude=_str_list(targets, "targets", "exclude", ()),
            local=_str_list(targets, "targets", "local", ()),
        ),
        range=RangeConfig(weeks=_int(range_, "range", "weeks", 8)),
        snapshot=SnapshotConfig(
            enabled=_bool(snapshot, "snapshot", "enabled", False),
            keep_weeks=_int(snapshot, "snapshot", "keep_weeks", 52),
        ),
        summary=SummaryConfig(
            language=_str(summary, "summary", "language", "ja"),
            max_chars=_int(summary, "summary", "max_chars", 200),
            disable_for=_str_list(summary, "summary", "disable_for", ()),
        ),
        output=OutputConfig(
            formats=formats,
            publish_local=_bool(output, "output", "publish_local", False),
        ),
    )


def load_config(path: Path | None) -> Config:
    """`path` が None または存在しない場合は既定値を返す。壊れたファイルは ConfigError にする。"""
    if path is None or not path.is_file():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: {error}") from error
    return config_from_dict(data)
