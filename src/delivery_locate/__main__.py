"""``python -m delivery_locate`` 入口。"""

from .cli import main

if __name__ == "__main__":  # pragma: no cover - 入口薄封装
    raise SystemExit(main())
