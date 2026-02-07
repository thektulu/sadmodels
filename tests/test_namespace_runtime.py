import importlib
import sys

import pytest

from sadmodels import NamespaceConfig, auto, configure
from sadmodels.extracted.django.conf import settings
from sadmodels.extracted.django.db import models


if not settings.configured:
    settings.configure(
        INSTALLED_NAMESPACES=[],
        DATABASES={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
    )


@pytest.fixture(autouse=True)
def reset_runtime():
    configure(namespaces={})
    yield
    configure(namespaces={})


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
    assert list(discovered) == ["auto_ns"]
    assert type(discovered["auto_ns"]).__name__ == "AutoConfig"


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
