"""T44 配置层：必填校验可读 / 优先级 / 脱敏 / 12 项覆盖。"""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_locate.config import CONFIG_SPEC, ConfigError, load_config

PROJECT = Path(__file__).resolve().parents[1]


def test_必填缺失报错可读():
    cfg = load_config(env={})
    with pytest.raises(ConfigError) as exc:
        cfg.require("SPACE_API_TOKEN")
    assert "SPACE_API_TOKEN" in str(exc)
    assert "用途" in str(exc)


def test_进程环境优先于_dotenv(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from_dotenv\n", encoding="utf-8")
    cfg = load_config(env={"LLM_MODEL": "from_env"}, dotenv_path=env_file)
    assert cfg.get("LLM_MODEL") == "from_env"


def test_dotenv_被读取(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nLLM_MODEL=from_dotenv\nLLM_TIMEOUT_S="45"\n', encoding="utf-8")
    cfg = load_config(env={}, dotenv_path=env_file)
    assert cfg.get("LLM_MODEL") == "from_dotenv"
    assert cfg.get("LLM_TIMEOUT_S") == "45"


def test_日志与报错不含凭据值():
    secret = "sk-SUPERSECRET-12345"
    cfg = load_config(env={"LLM_API_KEY": secret, "DELIVERY_API_TOKEN": "tok-ABC"})
    text = cfg.as_plain_text()
    assert secret not in text
    assert "******" in text
    assert "tok-ABC" not in text


def test_env_example_覆盖12项():
    example = (PROJECT / ".env.example").read_text(encoding="utf-8")
    for name in CONFIG_SPEC:
        assert name in example, f".env.example 缺 {name}"
    assert len(CONFIG_SPEC) == 12
