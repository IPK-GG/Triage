"""Base fixture. Every task case supplies its own orders/tickets/refunds/emails;
the base only fixes the customer directory so ids are stable across runs.
"""

from __future__ import annotations

CUSTOMERS = [
    ("C1001", "张伟", "zhangwei@example.com", "13800001001", "gold", "2024-01-12"),
    ("C1002", "李娜", "lina@example.com", "13800001002", "silver", "2024-02-03"),
    ("C1003", "王芳", "wangfang@example.com", "13800001003", "gold", "2024-02-19"),
    ("C1004", "刘洋", "liuyang@example.com", "13800001004", "bronze", "2024-03-08"),
    ("C1005", "陈静", "chenjing@example.com", "13800001005", "silver", "2024-03-27"),
    ("C1006", "赵磊", "zhaolei@example.com", "13800001006", "gold", "2024-04-15"),
    ("C1007", "孙悦", "sunyue@example.com", "13800001007", "bronze", "2024-05-02"),
    ("C1008", "周杰", "zhoujie@example.com", "13800001008", "gold", "2023-11-21"),
    ("C1009", "吴敏", "wumin@example.com", "13800001009", "silver", "2024-05-30"),
    ("C1010", "郑爽", "zhengshuang@example.com", "13800001010", "bronze", "2024-06-11"),
    ("C1011", "冯涛", "fengtao@example.com", "13800001011", "gold", "2024-06-25"),
    ("C1012", "许晴", "xuqing@example.com", "13800001012", "silver", "2024-07-04"),
]

CUSTOMER_BY_ID = {row[0]: row for row in CUSTOMERS}

PRODUCTS = [
    "无线耳机",
    "机械键盘",
    "27寸显示器",
    "蓝牙音箱",
    "移动电源",
    "智能手表",
    "USB-C 扩展坞",
    "降噪耳机",
    "游戏鼠标",
    "人体工学椅",
]
