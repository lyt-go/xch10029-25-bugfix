"""业务路由汇总：到账核验专用路由在前，通用资源路由在后。

receipt 路由使用 /api/fund-receipt/* 固定前缀且必须先于 resource 的
动态 /{module}/{entry_id} 匹配；main 按 ROUTERS 顺序 include_router。
"""
from __future__ import annotations

from app.routers import receipt, resource

ROUTERS = [receipt, resource]
