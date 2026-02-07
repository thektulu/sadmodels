from __future__ import annotations

import inspect
import re
import sys
from collections import OrderedDict
from importlib import import_module
from types import ModuleType
from typing import Mapping

_NAMESPACE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class NamespaceConfig:
    """
    Base config object for a namespace.

    Subclasses can override `startup()` and/or set `default_auto_field`.
    """

    migrations_module: str | None = None

    @property
    def default_auto_field(self) -> str:
        from sadmodels.extracted.django.conf import settings

        return settings.DEFAULT_AUTO_FIELD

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


def configure(
    *,
    namespaces: Mapping[str, NamespaceConfig | type[NamespaceConfig]],
    databases: Mapping[str, Mapping[str, object]] | None = None,
    default_migrations: str | None = None,
    use_tz: bool | None = None,
    time_zone: str | None = None,
    default_auto_field: str | None = None,
) -> SadRuntime:
    global _runtime
    from sadmodels.extracted.django.conf import settings

    normalized: OrderedDict[str, NamespaceConfig] = OrderedDict()
    for namespace, value in namespaces.items():
        validate_namespace_name(namespace)
        normalized[namespace] = _normalize_namespace_config(namespace, value)

    migration_modules: dict[str, str] = {}
    for namespace, config in normalized.items():
        if config.migrations_module:
            migration_modules[namespace] = config.migrations_module
        elif default_migrations:
            migration_modules[namespace] = f"{default_migrations}.{namespace}"

    if not settings.configured:
        if databases is None:
            raise TypeError("configure(...): 'databases' is required on first configure().")
        configure_kwargs: dict[str, object] = {
            "DATABASES": databases,
            "INSTALLED_NAMESPACES": list(normalized.keys()),
            "MIGRATION_MODULES": migration_modules,
        }
        if use_tz is not None:
            configure_kwargs["USE_TZ"] = use_tz
        if time_zone is not None:
            configure_kwargs["TIME_ZONE"] = time_zone
        if default_auto_field is not None:
            configure_kwargs["DEFAULT_AUTO_FIELD"] = default_auto_field
        settings.configure(**configure_kwargs)
    else:
        settings.INSTALLED_NAMESPACES = list(normalized.keys())
        settings.MIGRATION_MODULES = migration_modules
        if databases is not None:
            settings.DATABASES = databases
        if use_tz is not None:
            settings.USE_TZ = use_tz
        if time_zone is not None:
            settings.TIME_ZONE = time_zone
        if default_auto_field is not None:
            settings.DEFAULT_AUTO_FIELD = default_auto_field

    _runtime = SadRuntime(
        normalized, default_migrations=default_migrations
    )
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
