from __future__ import annotations

from fastapi import Request

from flexi_core.runtime import FlexiEngine, PubSub

from flexi_api.settings import Settings


def get_engine(request: Request) -> FlexiEngine:
    return request.app.state.engine  # type: ignore[no-any-return]


def get_pubsub(request: Request) -> PubSub:
    return request.app.state.pubsub  # type: ignore[no-any-return]


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]
