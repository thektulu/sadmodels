from __future__ import annotations

import copy
import inspect
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass
from importlib import import_module
from types import ModuleType
from typing import Mapping

_NAMESPACE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class RuntimeConfig:
    databases: dict[str, dict[str, object]]
    database_routers: list[object]
    use_tz: bool
    time_zone: str
    default_auto_field: str
    default_tablespace: str
    default_index_tablespace: str
    absolute_url_overrides: dict[str, object]
    auth_user_model: str
    debug: bool
    test_non_serialized_namespaces: list[str]


class NamespaceConfig:
    """
    Base config object for a namespace.

    Subclasses can override `startup()` and/or set `default_auto_field`.
    """

    migrations_module: str | None = None

    @property
    def default_auto_field(self) -> str:
        return get_default_auto_field()

    @property
    def _is_default_auto_field_overridden(self) -> bool:
        return self.__class__.default_auto_field is not NamespaceConfig.default_auto_field

    def startup(self, runtime: "SadRuntime") -> None:
        return None


class SadRuntime:
    def __init__(
        self,
        namespace_configs: OrderedDict[str, NamespaceConfig],
        *,
        default_migrations: str | None = None,
    ):
        self._namespace_configs = namespace_configs
        self.default_migrations = default_migrations
        self._activated = False

    @property
    def namespace_configs(self) -> Mapping[str, NamespaceConfig]:
        return self._namespace_configs

    def get_namespace_config(self, namespace: str) -> NamespaceConfig | None:
        return self._namespace_configs.get(namespace)

    def activate(self) -> "SadRuntime":
        if self._activated:
            return self
        for namespace, config in self._namespace_configs.items():
            config.startup(self)
        self._activated = True
        return self


_runtime: SadRuntime | None = None
_configured = False
_disabled_migration_namespaces: set[str] = set()
_config = RuntimeConfig(
    databases={},
    database_routers=[],
    use_tz=True,
    time_zone="America/Chicago",
    default_auto_field="sadmodels.extracted.django.db.models.BigAutoField",
    default_tablespace="",
    default_index_tablespace="",
    absolute_url_overrides={},
    auth_user_model="auth.User",
    debug=False,
    test_non_serialized_namespaces=[],
)


def validate_namespace_name(namespace: str) -> None:
    if not isinstance(namespace, str) or not namespace:
        raise TypeError("Namespace keys must be non-empty strings.")
    if _NAMESPACE_RE.fullmatch(namespace) is None:
        raise ValueError(
            f"Invalid namespace '{namespace}'. Namespaces must be identifiers (no dots)."
        )


def _normalize_namespace_config(
    namespace: str, value: NamespaceConfig | type[NamespaceConfig]
) -> NamespaceConfig:
    if inspect.isclass(value):
        if not issubclass(value, NamespaceConfig):
            raise TypeError(
                f"Namespace '{namespace}' config class must subclass NamespaceConfig."
            )
        try:
            return value()
        except TypeError as exc:
            raise TypeError(
                f"Namespace '{namespace}' config class must be instantiable without arguments."
            ) from exc
    if isinstance(value, NamespaceConfig):
        return value
    raise TypeError(
        f"Namespace '{namespace}' config must be a NamespaceConfig instance or class."
    )


def _copy_databases(
    databases: Mapping[str, Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    copied: dict[str, dict[str, object]] = {}
    for alias, conf in databases.items():
        copied[alias] = copy.deepcopy(dict(conf))
    return copied


def _reset_db_runtime_state() -> None:
    try:
        from sadmodels.extracted.django.db import connections, router
        from asgiref.local import Local
    except Exception:
        return
    try:
        connections.close_all()
    except Exception:
        pass
    # Drop per-thread cached wrappers so the next access rebuilds wrappers
    # with the currently configured backend class.
    connections._connections = Local(connections.thread_critical)
    connections._settings = None
    connections.__dict__.pop("settings", None)
    router._routers = None
    router.__dict__.pop("routers", None)


def configure(
    *,
    namespaces: Mapping[str, NamespaceConfig | type[NamespaceConfig]],
    databases: Mapping[str, Mapping[str, object]] | None = None,
    default_migrations: str | None = None,
    use_tz: bool | None = None,
    time_zone: str | None = None,
    default_auto_field: str | None = None,
    default_tablespace: str | None = None,
    default_index_tablespace: str | None = None,
    absolute_url_overrides: Mapping[str, object] | None = None,
    auth_user_model: str | None = None,
    database_routers: list[object] | None = None,
    debug: bool | None = None,
    test_non_serialized_namespaces: list[str] | None = None,
) -> SadRuntime:
    global _runtime, _configured, _disabled_migration_namespaces

    normalized: OrderedDict[str, NamespaceConfig] = OrderedDict()
    for namespace, value in namespaces.items():
        validate_namespace_name(namespace)
        normalized[namespace] = _normalize_namespace_config(namespace, value)

    if not _configured and databases is None:
        raise TypeError("configure(...): 'databases' is required on first configure().")

    if databases is not None:
        _config.databases = _copy_databases(databases)
    if use_tz is not None:
        _config.use_tz = use_tz
    if time_zone is not None:
        _config.time_zone = time_zone
    if default_auto_field is not None:
        _config.default_auto_field = default_auto_field
    if default_tablespace is not None:
        _config.default_tablespace = default_tablespace
    if default_index_tablespace is not None:
        _config.default_index_tablespace = default_index_tablespace
    if absolute_url_overrides is not None:
        _config.absolute_url_overrides = dict(absolute_url_overrides)
    if auth_user_model is not None:
        _config.auth_user_model = auth_user_model
    if database_routers is not None:
        _config.database_routers = list(database_routers)
    if debug is not None:
        _config.debug = debug
    if test_non_serialized_namespaces is not None:
        _config.test_non_serialized_namespaces = list(test_non_serialized_namespaces)

    _runtime = SadRuntime(normalized, default_migrations=default_migrations)
    _configured = True
    _disabled_migration_namespaces = set()
    _reset_db_runtime_state()
    return _runtime


def _resolve_auto_config(module: ModuleType, namespace: str) -> NamespaceConfig:
    config_value = getattr(module, "__sadconfig__", None)
    if config_value is None:
        return NamespaceConfig()
    return _normalize_namespace_config(namespace, config_value)


def auto(*module_paths: str) -> dict[str, NamespaceConfig]:
    discovered: OrderedDict[str, NamespaceConfig] = OrderedDict()
    for module_path in module_paths:
        module = import_module(module_path)
        module_namespace = getattr(module, "__sadnamespace__", None)
        if not isinstance(module_namespace, str) or not module_namespace:
            raise ValueError(
                f"Module '{module_path}' must define __sadnamespace__ as a non-empty string."
            )
        validate_namespace_name(module_namespace)

        config = _resolve_auto_config(module, module_namespace)
        existing = discovered.get(module_namespace)
        if existing is None:
            discovered[module_namespace] = config
            continue
        if type(existing) is not type(config):
            raise ValueError(
                f"Conflicting __sadconfig__ for namespace '{module_namespace}' discovered via auto()."
            )
    return dict(discovered)


def get_runtime() -> SadRuntime | None:
    return _runtime


def is_configured() -> bool:
    return _configured


def has_configured_namespaces() -> bool:
    return _runtime is not None and bool(_runtime.namespace_configs)


def get_configured_namespace_config(namespace: str) -> NamespaceConfig | None:
    if _runtime is None:
        return None
    return _runtime.get_namespace_config(namespace)


def get_default_migrations() -> str | None:
    if _runtime is None:
        return None
    return _runtime.default_migrations


def set_disabled_migration_namespaces(namespaces: set[str]) -> None:
    global _disabled_migration_namespaces
    _disabled_migration_namespaces = set(namespaces)


def get_disabled_migration_namespaces() -> set[str]:
    return set(_disabled_migration_namespaces)


def get_databases() -> dict[str, dict[str, object]]:
    if not _configured:
        raise RuntimeError(
            "sadmodels is not configured. Call sadmodels.configure(databases=..., namespaces=...) first."
        )
    return _config.databases


def get_database_routers() -> list[object]:
    return _config.database_routers


def get_use_tz() -> bool:
    return _config.use_tz


def get_time_zone() -> str:
    return _config.time_zone


def get_default_auto_field() -> str:
    return _config.default_auto_field


def get_default_tablespace() -> str:
    return _config.default_tablespace


def get_default_index_tablespace() -> str:
    return _config.default_index_tablespace


def get_absolute_url_overrides() -> dict[str, object]:
    return _config.absolute_url_overrides


def get_auth_user_model() -> str:
    return _config.auth_user_model


def get_debug() -> bool:
    return _config.debug


def get_test_non_serialized_namespaces() -> list[str]:
    return _config.test_non_serialized_namespaces


def get_module_declared_namespace(module_name: str) -> str | None:
    module = sys.modules.get(module_name)
    if module is None:
        return None
    declared = getattr(module, "__sadnamespace__", None)
    if declared is None:
        return None
    if not isinstance(declared, str) or not declared:
        raise TypeError(
            f"Module '{module_name}' defines __sadnamespace__ but it is not a non-empty string."
        )
    return declared
