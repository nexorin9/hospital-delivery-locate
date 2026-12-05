"""配置层：环境变量加载 + .env，零硬编码凭据。

优先级：进程环境变量 > .env 文件。必填项缺失时报可读中文，明确指出缺哪个变量、
这个变量干什么用，不打印凭据值本身。日志与报错永远不回显密钥。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# 变量名 → (用途, 是否必填)
CONFIG_SPEC: dict[str, tuple[str, bool]] = {
    "SPACE_BASE_URL": ("空间资产正式接口地址（读侧 A）", False),
    "SPACE_API_TOKEN": ("空间资产接口 Bearer 令牌", False),
    "SPACE_DB_DSN": ("空间资产只读库连接串（读侧 C）", False),
    "SPACE_DB_USER": ("空间资产只读库账号", False),
    "SPACE_DB_PASSWORD": ("空间资产只读库口令", False),
    "DELIVERY_BASE_URL": ("配送调度系统写回接口地址", False),
    "DELIVERY_API_TOKEN": ("配送调度系统 Bearer 令牌", False),
    "LLM_BASE_URL": ("模型 OpenAI-compatible 服务地址", False),
    "LLM_API_KEY": ("模型服务 API Key", False),
    "LLM_MODEL": ("模型名", False),
    "LLM_TIMEOUT_S": ("模型调用超时秒数", False),
    "LLM_MAX_RETRIES": ("模型调用最大重试次数", False),
}

SECRET_SUFFIXES = ("TOKEN", "KEY", "PASSWORD", "DSN")


class ConfigError(ValueError):
    """必填配置缺失。"""


def is_secret(name: str) -> bool:
    return any(name.endswith(suffix) for suffix in SECRET_SUFFIXES)


def parse_dotenv(path: Path) -> dict[str, str]:
    """读 .env：``KEY=VALUE`` 行，忽略注释与空行；引号包裹的值去掉引号。"""
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        out[key] = value
    return out


@dataclass
class Config:
    """配置快照。所有字段来自环境变量或 .env，代码中无凭据字面量。"""

    values: dict[str, str]

    def get(self, name: str, default: str = "") -> str:
        return self.values.get(name, default)

    def require(self, name: str, purpose: str | None = None) -> str:
        value = self.values.get(name, "")
        if not value or not value.strip():
            desc = purpose or CONFIG_SPEC.get(name, (name, False))[0]
            raise ConfigError(f"缺少必填配置 {name}（用途：{desc}）；请设置环境变量或写入 .env")
        return value

    def require_many(self, names: list[str]) -> dict[str, str]:
        return {name: self.require(name) for name in names}

    def redacted(self) -> dict[str, str]:
        """用于日志/报错：凭据值一律以 ****** 代替。"""
        return {
            k: ("******" if is_secret(k) and v else v)
            for k, v in self.values.items()
        }

    def as_plain_text(self) -> str:
        """配置的可打印文本，永不含凭据值。"""
        return "\n".join(f"{k}={v}" for k, v in self.redacted().items())


def load_config(
    env: dict[str, str] | None = None,
    dotenv_path: str | Path | None = None,
) -> Config:
    """加载配置：先读 .env，再用进程环境变量覆盖。"""
    dotenv = parse_dotenv(Path(dotenv_path)) if dotenv_path else {}
    # 仅在未显式给 env 时读真实进程环境；显式 env 便于测试隔离。
    source = os.environ if env is None else env
    values: dict[str, str] = {}
    for name in CONFIG_SPEC:
        if name in source and source[name] != "":
            values[name] = source[name]
        elif name in dotenv:
            values[name] = dotenv[name]
    # 允许 env 里出现未在 CONFIG_SPEC 登记的键（测试可注入哨兵）。
    for name, value in source.items():
        if name not in values and value != "":
            values[name] = value
    return Config(values=values)
