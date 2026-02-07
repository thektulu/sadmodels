from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from sadmodels.extracted.django.core.exceptions import ImproperlyConfigured


def unwrap_dbapi_connection(connection: Any) -> Any:
    """
    Return the raw DB-API connection from SQLAlchemy wrappers.
    """
    if hasattr(connection, "driver_connection"):
        return connection.driver_connection
    if hasattr(connection, "connection"):
        return connection.connection
    return connection


def get_sqlalchemy_options(settings_dict: Mapping[str, Any]) -> dict[str, Any]:
    options = settings_dict.get("OPTIONS") or {}
    raw = options.get("sqlalchemy")
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ImproperlyConfigured(
            "DATABASES['...']['OPTIONS']['sqlalchemy'] must be a mapping when provided."
        )
    return dict(raw)


def create_sqlalchemy_engine(
    *,
    settings_dict: Mapping[str, Any],
    default_url: str,
    creator: Callable[[], Any],
) -> Engine:
    sa_options = get_sqlalchemy_options(settings_dict)
    url = sa_options.pop("url", default_url)
    if not isinstance(url, str) or not url:
        raise ImproperlyConfigured(
            "DATABASES['...']['OPTIONS']['sqlalchemy']['url'] must be a non-empty string."
        )
    return create_engine(url, creator=creator, **sa_options)
