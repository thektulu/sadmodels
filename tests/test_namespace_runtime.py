import importlib
import sys

import pytest

from sadmodels import NamespaceConfig, auto, configure
from sadmodels.extracted.django.db.migrations.loader import MigrationLoader
from sadmodels.extracted.django.db import models
from sadmodels.extracted.django.namespaces.registry import namespaces as global_apps


@pytest.fixture(autouse=True)
def reset_runtime():
    global_apps.namespace_configs = {}
    global_apps.stored_namespace_configs = []
    global_apps.apps_ready = False
    global_apps.models_ready = False
    global_apps.ready = False
    global_apps.loading = False
    global_apps._pending_operations.clear()
    global_apps.ready_event.clear()
    global_apps.clear_cache()

    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
        namespaces={},
    )
    yield
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
        namespaces={},
    )
    global_apps.namespace_configs = {}
    global_apps.stored_namespace_configs = []
    global_apps.apps_ready = False
    global_apps.models_ready = False
    global_apps.ready = False
    global_apps.loading = False
    global_apps._pending_operations.clear()
    global_apps.ready_event.clear()
    global_apps.clear_cache()


def test_model_namespace_via_class_keyword():
    configure(namespaces={"kw_ns": NamespaceConfig()})

    class KeywordNamespaceModel(models.Model, namespace="kw_ns"):
        name = models.CharField(max_length=12)

    assert KeywordNamespaceModel._meta.namespace == "kw_ns"


def test_model_namespace_via_module_default():
    module = sys.modules[__name__]
    old = getattr(module, "__sadnamespace__", None)
    module.__sadnamespace__ = "module_ns"
    try:
        configure(namespaces={"module_ns": NamespaceConfig()})

        class ModuleNamespaceModel(models.Model):
            name = models.CharField(max_length=12)

        assert ModuleNamespaceModel._meta.namespace == "module_ns"
    finally:
        if old is None:
            delattr(module, "__sadnamespace__")
        else:
            module.__sadnamespace__ = old


def test_conflicting_namespace_sources_error():
    module = sys.modules[__name__]
    old = getattr(module, "__sadnamespace__", None)
    module.__sadnamespace__ = "module_ns"
    try:
        configure(
            namespaces={
                "module_ns": NamespaceConfig(),
                "other_ns": NamespaceConfig(),
            }
        )
        with pytest.raises(TypeError, match="Conflicting namespace declarations"):

            class ConflictingNamespaceModel(models.Model, namespace="other_ns"):
                name = models.CharField(max_length=12)
    finally:
        if old is None:
            delattr(module, "__sadnamespace__")
        else:
            module.__sadnamespace__ = old


def test_unconfigured_namespace_is_rejected():
    configure(namespaces={"allowed": NamespaceConfig()})

    with pytest.raises(RuntimeError, match="not configured"):

        class UnconfiguredNamespaceModel(models.Model, namespace="blocked"):
            name = models.CharField(max_length=12)


def test_auto_reads_namespace_and_optional_config(tmp_path, monkeypatch):
    module_name = "auto_namespace_mod"
    (tmp_path / f"{module_name}.py").write_text(
        (
            "from sadmodels import NamespaceConfig\n"
            "__sadnamespace__ = 'auto_ns'\n"
            "class AutoConfig(NamespaceConfig):\n"
            "    pass\n"
            "__sadconfig__ = AutoConfig\n"
        ),
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    discovered = auto(module_name)
    assert discovered == {"auto_ns": module_name}
    assert module_name not in sys.modules


def test_configure_accepts_module_path_and_applies_module_sadconfig_on_activate(
    tmp_path, monkeypatch
):
    module_name = "lazy_namespace_mod"
    (tmp_path / f"{module_name}.py").write_text(
        (
            "from sadmodels import NamespaceConfig\n"
            "__sadnamespace__ = 'lazy_ns'\n"
            "startup_calls = []\n"
            "class LazyConfig(NamespaceConfig):\n"
            "    def startup(self, runtime):\n"
            "        startup_calls.append('started')\n"
            "__sadconfig__ = LazyConfig\n"
            "from sadmodels.extracted.django.db import models\n"
            "class LazyThing(models.Model):\n"
            "    name = models.CharField(max_length=12)\n"
        ),
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    sad = configure(namespaces={"lazy_ns": module_name})
    assert module_name not in sys.modules

    sad.activate()

    loaded = sys.modules[module_name]
    assert loaded.startup_calls == ["started"]
    assert type(sad.namespace_configs["lazy_ns"]).__name__ == "LazyConfig"
    assert loaded.LazyThing._meta.namespace == "lazy_ns"


def test_activate_rejects_module_declared_namespace_mismatch(tmp_path, monkeypatch):
    module_name = "mismatch_namespace_mod"
    (tmp_path / f"{module_name}.py").write_text(
        "__sadnamespace__ = 'other_ns'\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    sad = configure(namespaces={"expected_ns": module_name})
    with pytest.raises(ValueError, match="runtime configured"):
        sad.activate()


def test_activate_runs_startup_hooks_in_insertion_order():
    calls = []

    class FirstConfig(NamespaceConfig):
        def startup(self, runtime):
            calls.append("first")

    class SecondConfig(NamespaceConfig):
        def startup(self, runtime):
            calls.append("second")

    sad = configure(
        namespaces={
            "first_ns": FirstConfig,
            "second_ns": SecondConfig,
        }
    )
    sad.activate()
    sad.activate()

    assert calls == ["first", "second"]


def test_configure_rejects_dotted_namespace_name():
    with pytest.raises(ValueError, match="no dots"):
        configure(namespaces={"vendor.pkg": NamespaceConfig()})


def test_default_migrations_maps_to_namespace_submodule():
    configure(
        namespaces={"vendor_pkg": NamespaceConfig()},
        default_migrations="project_migrations",
    )
    module_path, explicit = MigrationLoader.migrations_module("vendor_pkg")
    assert module_path == "project_migrations.vendor_pkg"
    assert explicit is True


def test_namespace_config_specific_migrations_module_overrides_default_migrations():
    class VendorConfig(NamespaceConfig):
        migrations_module = "vendor_pkg_migrations"

    configure(
        namespaces={"vendor_pkg": VendorConfig()},
        default_migrations="project_migrations",
    )
    module_path, explicit = MigrationLoader.migrations_module("vendor_pkg")
    assert module_path == "vendor_pkg_migrations"
    assert explicit is True


def test_migrations_module_requires_configured_namespace():
    configure(namespaces={})
    with pytest.raises(LookupError, match="Unknown namespace"):
        MigrationLoader.migrations_module("missing")


def test_configure_auto_injects_internal_migrations_namespace():
    sad = configure(namespaces={"core": NamespaceConfig()})
    assert "migrations" in sad.namespace_configs


def test_legacy_registry_marks_global_registry_ready():
    sad = configure(namespaces={"legacy_ns": NamespaceConfig()}).activate()
    sad.legacy_registry()

    assert global_apps.apps_ready is True
    assert global_apps.models_ready is True
    assert "legacy_ns" in global_apps.namespace_configs


def test_legacy_registry_supports_models_defined_after_activation():
    sad = configure(namespaces={"late_ns": NamespaceConfig()}).activate()

    class LateModel(models.Model, namespace="late_ns"):
        name = models.CharField(max_length=12)

    sad.legacy_registry()

    looked_up = global_apps.get_model("late_ns", "LateModel")
    assert looked_up is LateModel
