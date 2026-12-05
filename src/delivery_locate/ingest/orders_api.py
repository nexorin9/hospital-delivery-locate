"""配送单正式接口 reader（入站③的第二条路）。

GET {DELIVERY_BASE_URL}/api/v1/delivery-orders?shift=AM&date={date}
Authorization: Bearer $DELIVERY_API_TOKEN。失败路径（超时/错误码/部分成功）显式
报错或标出缺哪几单，不当作空批次。
"""

from __future__ import annotations

import httpx

from ..config import Config
from ..models import DeliveryOrder
from .orders_file import OrderReadError

# 接口字段 → 内部字段（与文件路列名口径一致）
FIELD_MAP = {
    "order_no": "order_no", "start_text": "start_text", "end_text": "end_text",
    "meal_shift": "meal_shift", "dept": "dept", "deadline": "deadline", "remark": "remark",
}


class PartialOrderFailure(OrderReadError):
    """部分单据返回失败：明确标出缺哪几单。"""

    def __init__(self, failed: list[str]):
        self.failed = failed
        super().__init__(f"配送单接口部分单据失败，缺失单号：{'、'.join(failed)}")


class OrdersApiAdapter:
    """配送单接口 adapter，共享 fetch() 协议。"""

    def __init__(self, config: Config, client: httpx.Client | None = None,
                 shift: str = "AM", date: str = ""):
        self.config = config
        self._client = client
        self.shift = shift
        self.date = date

    def fetch(self) -> list[DeliveryOrder]:
        base = self.config.get("DELIVERY_BASE_URL", "").rstrip("/")
        if not base:
            raise OrderReadError("DELIVERY_BASE_URL 未配置，无法读取配送单接口")
        token = self.config.get("DELIVERY_API_TOKEN", "")
        headers = {"Authorization": f"Bearer {token}"}
        params = {"shift": self.shift, "date": self.date}
        client = self._client or httpx.Client(timeout=10.0)
        try:
            resp = client.get(base + "/api/v1/delivery-orders", params=params, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise OrderReadError(f"配送单接口请求失败（{type(exc).__name__}）") from exc
        if resp.status_code >= 500:
            raise OrderReadError(f"配送单接口 {resp.status_code} 服务端错误")
        if resp.status_code >= 400:
            raise OrderReadError(f"配送单接口 {resp.status_code} 客户端错误")
        data = resp.json()
        items = data.get("orders", data.get("items", []))
        failed = [str(x) for x in data.get("failed_order_nos", [])]
        if failed:
            raise PartialOrderFailure(failed)
        if not items:
            raise OrderReadError("配送单接口返回空批次，拒绝当作空结果")
        orders: list[DeliveryOrder] = []
        for i, raw in enumerate(items, start=1):
            kwargs = {field: str(raw.get(src, "")).strip()
                      for field, src in FIELD_MAP.items() if field == src}
            kwargs["raw_row_no"] = i
            orders.append(DeliveryOrder(**kwargs))
        return orders
