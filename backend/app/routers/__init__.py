"""业务路由汇总：联系人授权与业务引擎先于资源动态路由注册，避免路径冲突。"""
from __future__ import annotations

from app.routers import business, contact, resource

ROUTERS = [contact, business, resource]
