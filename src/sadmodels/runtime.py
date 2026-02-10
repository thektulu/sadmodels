from __future__ import annotations

import ast
import copy
import importlib.util
import inspect
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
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


class _LazyModuleNamespaceConfig(NamespaceConfig):
    """Placeholder config that imports a model module during runtime activation."""

    def __init__(self, module_path: str):
        self.module_path = module_path


class _LegacyRegistryNamespaceConfig:
    """Minimal namespace config shim for extracted global registry compatibility."""

    def __init__(self, label: str, module: ModuleType, models: dict[str, object]):
        self.label = label
        self.name = label
        self.module = module
        module_file = getattr(module, "__file__", None)
        if module_file:
            self.path = str(Path(module_file).resolve().parent)
        else:
            self.path = str(Path.cwd())
        self.models_module = None
        self.models = models
        self.namespaces = None
        self.verbose_name = label.title()

    def get_model(self, model_name: str, require_ready: bool = True):
        if require_ready:
            self.namespaces.check_models_ready()
        else:
            self.namespaces.check_namespaces_ready()
        try:
            return self.models[model_name.lower()]
        except KeyError as exc:
            raise LookupError(
                "Namespace '%s' doesn't have a '%s' model." % (self.label, model_name)
            ) from exc

    def get_models(self, include_auto_created: bool = False, include_swapped: bool = False):
        self.namespaces.check_models_ready()
        for model in self.models.values():
            if model._meta.auto_created and not include_auto_created:
                continue
            if model._meta.swapped and not include_swapped:
                continue
            yield model

    def import_models(self) -> None:
        self.models = self.namespaces.all_models[self.label]

    def ready(self) -> None:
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
        for namespace, config in tuple(self._namespace_configs.items()):
            config = _resolve_activate_namespace_config(namespace, config)
            self._namespace_configs[namespace] = config
            config.startup(self)
        self._activated = True
        return self

    def legacy_registry(self) -> "SadRuntime":
        """
        Populate extracted global namespace registry from current runtime state.

        Use this only for remaining extracted-Django paths that still require
        `apps_ready/models_ready` semantics.
        """
        from sadmodels.extracted.django.namespaces.registry import (
            namespaces as global_apps,
        )

        legacy_configs: OrderedDict[str, _LegacyRegistryNamespaceConfig] = OrderedDict()
        for namespace in self._namespace_configs:
            models_dict = global_apps.all_models[namespace]
            module = _find_namespace_module(namespace)
            legacy_config = _LegacyRegistryNamespaceConfig(namespace, module, models_dict)
            legacy_config.namespaces = global_apps
            legacy_configs[namespace] = legacy_config

        global_apps.namespace_configs = legacy_configs
        global_apps.apps_ready = True
        global_apps.models_ready = True
        global_apps.ready = True
        global_apps.loading = False
        global_apps.ready_event.set()
        global_apps.clear_cache()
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
    namespace: str, value: NamespaceConfig | type[NamespaceConfig] | str
) -> NamespaceConfig:
    if isinstance(value, str):
        if not value:
            raise TypeError(
                f"Namespace '{namespace}' module path must be a non-empty string."
            )
        return _LazyModuleNamespaceConfig(value)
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
        f"Namespace '{namespace}' config must be a NamespaceConfig instance, class, or module path string."
    )


def _extract_declared_namespace_from_source(module_path: str) -> str:
    spec = importlib.util.find_spec(module_path)
    if spec is None or spec.origin is None:
        raise ValueError(
            f"Could not locate source for module '{module_path}' while processing auto()."
        )
    if spec.origin in {"built-in", "frozen"}:
        raise ValueError(
            f"Module '{module_path}' has no Python source; auto() requires source modules."
        )
    with open(spec.origin, "r", encoding="utf-8") as source_file:
        source = source_file.read()
    tree = ast.parse(source, filename=spec.origin)
    saw_namespace_assignment = False
    for stmt in tree.body:
        value_node = None
        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) != 1:
                continue
            target = stmt.targets[0]
            if not isinstance(target, ast.Name) or target.id != "__sadnamespace__":
                continue
            saw_namespace_assignment = True
            value_node = stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            if not isinstance(stmt.target, ast.Name) or stmt.target.id != "__sadnamespace__":
                continue
            saw_namespace_assignment = True
            value_node = stmt.value
        else:
            continue
        if isinstance(value_node, ast.Constant) and isinstance(value_node.value, str):
            namespace = value_node.value
            validate_namespace_name(namespace)
            return namespace
    if saw_namespace_assignment:
        raise ValueError(
            f"Module '{module_path}' must assign __sadnamespace__ to a string literal for auto()."
        )
    raise ValueError(
        f"Module '{module_path}' must define __sadnamespace__ for auto()."
    )


def _resolve_activate_namespace_config(
    namespace: str, config: NamespaceConfig
) -> NamespaceConfig:
    if not isinstance(config, _LazyModuleNamespaceConfig):
        return config
    module = import_module(config.module_path)
    module_namespace = getattr(module, "__sadnamespace__", None)
    if module_namespace is not None:
        if not isinstance(module_namespace, str) or not module_namespace:
            raise TypeError(
                f"Module '{config.module_path}' defines __sadnamespace__ but it is not a non-empty string."
            )
        validate_namespace_name(module_namespace)
        if module_namespace != namespace:
            raise ValueError(
                f"Module '{config.module_path}' declares namespace '{module_namespace}' "
                f"but runtime configured it as '{namespace}'."
            )
    config_value = getattr(module, "__sadconfig__", None)
    if config_value is None and hasattr(module, "__saconfig__"):
        # Temporary compatibility alias for older conversations.
        config_value = getattr(module, "__saconfig__")
    if config_value is None:
        return NamespaceConfig()
    if isinstance(config_value, str):
        raise TypeError(
            f"Module '{config.module_path}' defines __sadconfig__ as a string, "
            "but __sadconfig__ must be a NamespaceConfig instance or class."
        )
    return _normalize_namespace_config(namespace, config_value)


def _find_namespace_module(namespace: str) -> ModuleType:
    # Prefer modules explicitly declaring this namespace.
    for module in tuple(sys.modules.values()):
        if not isinstance(module, ModuleType):
            continue
        if getattr(module, "__sadnamespace__", None) == namespace:
            return module
    # Otherwise infer from any already registered model module.
    try:
        from sadmodels.extracted.django.namespaces.registry import (
            namespaces as global_apps,
        )
    except Exception:
        global_apps = None
    if global_apps is not None:
        namespace_models = global_apps.all_models.get(namespace, {})
        if namespace_models:
            first_model = next(iter(namespace_models.values()))
            module = sys.modules.get(first_model.__module__)
            if isinstance(module, ModuleType):
                return module
            return import_module(first_model.__module__)
    # Stable fallback module for synthetic namespace configs.
    main_module = sys.modules.get("__main__")
    if isinstance(main_module, ModuleType):
        return main_module
    return import_module("sadmodels")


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
    namespaces: Mapping[str, NamespaceConfig | type[NamespaceConfig] | str],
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

    effective_namespaces: OrderedDict[str, NamespaceConfig | type[NamespaceConfig] | str] = (
        OrderedDict(namespaces)
    )
    # Internal migration recorder model uses the "migrations" namespace.
    effective_namespaces.setdefault("migrations", NamespaceConfig())

    normalized: OrderedDict[str, NamespaceConfig] = OrderedDict()
    for namespace, value in effective_namespaces.items():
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


def auto(*module_paths: str) -> dict[str, str]:
    discovered: OrderedDict[str, str] = OrderedDict()
    for module_path in module_paths:
        module_namespace = _extract_declared_namespace_from_source(module_path)
        existing = discovered.get(module_namespace)
        if existing is None:
            discovered[module_namespace] = module_path
            continue
        if existing != module_path:
            raise ValueError(
                f"Conflicting modules for namespace '{module_namespace}' discovered via auto()."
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
