import functools
import sys
import threading
import warnings
from collections import Counter, defaultdict
from functools import partial

from sadmodels.extracted.django.core.exceptions import AppRegistryNotReady, ImproperlyConfigured

from .config import NamespaceConfig


class Namespaces:
    """
    A registry that stores the configuration of installed applications.

    It also keeps track of models, e.g. to provide reverse relations.
    """

    def __init__(self, installed_namespaces=()):
        # installed_namespaces is set to None when creating the main registry
        # because it cannot be populated at that point. Other registries must
        # provide a list of installed namespaces and are populated immediately.
        if installed_namespaces is None and hasattr(sys.modules[__name__], "namespaces"):
            raise RuntimeError("You must supply an installed_namespaces argument.")

        # Mapping of namespace labels => model names => model classes. Every time a
        # model is imported, ModelBase.__new__ calls namespaces.register_model which
        # creates an entry in all_models. All imported models are registered,
        # regardless of whether they're defined in an installed application
        # and whether the registry has been populated. Since it isn't possible
        # to reimport a module safely (it could reexecute initialization code)
        # all_models is never overridden or reset.
        self.all_models = defaultdict(dict)

        # Mapping of labels to NamespaceConfig instances for installed namespaces.
        self.namespace_configs = {}

        # Stack of namespace_configs. Used to store the current state in
        # set_available_namespaces and set_installed_namespaces.
        self.stored_namespace_configs = []

        # Whether the registry is populated.
        self.apps_ready = self.models_ready = self.ready = False
        # For the autoreloader.
        self.ready_event = threading.Event()

        # Lock for thread-safe population.
        self._lock = threading.RLock()
        self.loading = False

        # Maps ("namespace", "modelname") tuples to lists of functions to be
        # called when the corresponding model is ready. Used by this class's
        # `lazy_model_operation()` and `do_pending_operations()` methods.
        self._pending_operations = defaultdict(list)

        # Populate namespaces and models, unless it's the main registry.
        if installed_namespaces is not None:
            self.populate(installed_namespaces)

    def populate(self, installed_namespaces=None):
        """
        Load application configurations and models.

        Import each application module and then each model module.

        It is thread-safe and idempotent, but not reentrant.
        """
        if self.ready:
            return

        # populate() might be called by two threads in parallel on servers
        # that create threads before initializing the WSGI callable.
        with self._lock:
            if self.ready:
                return

            # An RLock prevents other threads from entering this section. The
            # compare and set operation below is atomic.
            if self.loading:
                # Prevent reentrant calls to avoid running NamespaceConfig.ready()
                # methods twice.
                raise RuntimeError("populate() isn't reentrant")
            self.loading = True

            # Phase 1: initialize namespace configs and import namespace modules.
            for entry in installed_namespaces:
                if isinstance(entry, NamespaceConfig):
                    namespace_config = entry
                else:
                    namespace_config = NamespaceConfig.create(entry)
                if namespace_config.label in self.namespace_configs:
                    raise ImproperlyConfigured(
                        "Application labels aren't unique, "
                        "duplicates: %s" % namespace_config.label
                    )

                self.namespace_configs[namespace_config.label] = namespace_config
                namespace_config.namespaces = self

            # Check for duplicate namespace names.
            counts = Counter(
                namespace_config.name for namespace_config in self.namespace_configs.values()
            )
            duplicates = [name for name, count in counts.most_common() if count > 1]
            if duplicates:
                raise ImproperlyConfigured(
                    "Application names aren't unique, "
                    "duplicates: %s" % ", ".join(duplicates)
                )

            self.apps_ready = True

            # Phase 2: import models modules.
            for namespace_config in self.namespace_configs.values():
                namespace_config.import_models()

            self.clear_cache()

            self.models_ready = True

            # Phase 3: run ready() methods of namespace configs.
            for namespace_config in self.get_namespace_configs():
                namespace_config.ready()

            self.ready = True
            self.ready_event.set()

    def check_namespaces_ready(self):
        """Raise an exception if all namespaces haven't been imported yet."""
        if not self.apps_ready:
            from sadmodels.extracted.django.conf import settings

            # If "not ready" is due to unconfigured settings, accessing
            # INSTALLED_NAMESPACES raises a more helpful ImproperlyConfigured
            # exception.
            settings.INSTALLED_NAMESPACES
            raise AppRegistryNotReady("Namespaces aren't loaded yet.")

    def check_models_ready(self):
        """Raise an exception if all models haven't been imported yet."""
        if not self.models_ready:
            raise AppRegistryNotReady("Models aren't loaded yet.")

    def get_namespace_configs(self):
        """Import applications and return an iterable of namespace configs."""
        self.check_namespaces_ready()
        return self.namespace_configs.values()

    def get_namespace_config(self, namespace):
        """
        Import applications and returns an namespace config for the given label.

        Raise LookupError if no application exists with this label.
        """
        self.check_namespaces_ready()
        try:
            return self.namespace_configs[namespace]
        except KeyError:
            message = "No installed namespace with label '%s'." % namespace
            for namespace_config in self.get_namespace_configs():
                if namespace_config.name == namespace:
                    message += " Did you mean '%s'?" % namespace_config.label
                    break
            raise LookupError(message)

    # This method is performance-critical at least for Django's test suite.
    @functools.cache
    def get_models(self, include_auto_created=False, include_swapped=False):
        """
        Return a list of all installed models.

        By default, the following models aren't included:

        - auto-created models for many-to-many relations without
          an explicit intermediate table,
        - models that have been swapped out.

        Set the corresponding keyword argument to True to include such models.
        """
        self.check_models_ready()

        result = []
        for namespace_config in self.namespace_configs.values():
            result.extend(namespace_config.get_models(include_auto_created, include_swapped))
        return result

    def get_model(self, namespace, model_name=None, require_ready=True):
        """
        Return the model matching the given namespace and model_name.

        As a shortcut, namespace may be in the form <namespace>.<model_name>.

        model_name is case-insensitive.

        Raise LookupError if no application exists with this label, or no
        model exists with this name in the application. Raise ValueError if
        called with a single argument that doesn't contain exactly one dot.
        """
        if require_ready:
            self.check_models_ready()
        else:
            self.check_namespaces_ready()

        if model_name is None:
            namespace, model_name = namespace.split(".")

        namespace_config = self.get_namespace_config(namespace)

        if not require_ready and namespace_config.models is None:
            namespace_config.import_models()

        return namespace_config.get_model(model_name, require_ready=require_ready)

    def register_model(self, namespace, model):
        # Since this method is called when models are imported, it cannot
        # perform imports because of the risk of import loops. It mustn't
        # call get_namespace_config().
        model_name = model._meta.model_name
        namespace_models = self.all_models[namespace]
        if model_name in namespace_models:
            if (
                model.__name__ == namespace_models[model_name].__name__
                and model.__module__ == namespace_models[model_name].__module__
            ):
                warnings.warn(
                    "Model '%s.%s' was already registered. Reloading models is not "
                    "advised as it can lead to inconsistencies, most notably with "
                    "related models." % (namespace, model_name),
                    RuntimeWarning,
                    stacklevel=2,
                )
            else:
                raise RuntimeError(
                    "Conflicting '%s' models in application '%s': %s and %s."
                    % (model_name, namespace, namespace_models[model_name], model)
                )
        namespace_models[model_name] = model
        self.do_pending_operations(model)
        self.clear_cache()

    def is_installed(self, namespace_name):
        """
        Check whether an application with this name exists in the registry.

        namespace_name is the full name of the namespace e.g. 'django.contrib.admin'.
        """
        self.check_namespaces_ready()
        return any(ac.name == namespace_name for ac in self.namespace_configs.values())

    def get_containing_namespace_config(self, object_name):
        """
        Look for an namespace config containing a given object.

        object_name is the dotted Python path to the object.

        Return the namespace config for the inner application in case of nesting.
        Return None if the object isn't in any registered namespace config.
        """
        self.check_namespaces_ready()
        candidates = []
        for namespace_config in self.namespace_configs.values():
            if object_name.startswith(namespace_config.name):
                subpath = object_name.removeprefix(namespace_config.name)
                if subpath == "" or subpath[0] == ".":
                    candidates.append(namespace_config)
        if candidates:
            return sorted(candidates, key=lambda ac: -len(ac.name))[0]

    def get_registered_model(self, namespace, model_name):
        """
        Similar to get_model(), but doesn't require that an namespace exists with
        the given namespace.

        It's safe to call this method at import time, even while the registry
        is being populated.
        """
        model = self.all_models[namespace].get(model_name.lower())
        if model is None:
            raise LookupError("Model '%s.%s' not registered." % (namespace, model_name))
        return model

    @functools.cache
    def get_swappable_settings_name(self, to_string):
        """
        For a given model string (e.g. "auth.User"), return the name of the
        corresponding settings name if it refers to a swappable model. If the
        referred model is not swappable, return None.

        This method is decorated with @functools.cache because it's performance
        critical when it comes to migrations. Since the swappable settings
        don't change after Django has loaded the settings, there is no reason
        to get the respective settings attribute over and over again.
        """
        to_string = to_string.lower()
        for model in self.get_models(include_swapped=True):
            swapped = model._meta.swapped
            # Is this model swapped out for the model given by to_string?
            if swapped and swapped.lower() == to_string:
                return model._meta.swappable
            # Is this model swappable and the one given by to_string?
            if model._meta.swappable and model._meta.label_lower == to_string:
                return model._meta.swappable
        return None

    def set_available_namespaces(self, available):
        """
        Restrict the set of installed namespaces used by get_namespace_config[s].

        available must be an iterable of application names.

        set_available_namespaces() must be balanced with unset_available_namespaces().

        Primarily used for performance optimization in TransactionTestCase.

        This method is safe in the sense that it doesn't trigger any imports.
        """
        available = set(available)
        installed = {namespace_config.name for namespace_config in self.get_namespace_configs()}
        if not available.issubset(installed):
            raise ValueError(
                "Available namespaces isn't a subset of installed namespaces, extra namespaces: %s"
                % ", ".join(available - installed)
            )

        self.stored_namespace_configs.append(self.namespace_configs)
        self.namespace_configs = {
            label: namespace_config
            for label, namespace_config in self.namespace_configs.items()
            if namespace_config.name in available
        }
        self.clear_cache()

    def unset_available_namespaces(self):
        """Cancel a previous call to set_available_namespaces()."""
        self.namespace_configs = self.stored_namespace_configs.pop()
        self.clear_cache()

    def set_installed_namespaces(self, installed):
        """
        Enable a different set of installed namespaces for get_namespace_config[s].

        installed must be an iterable in the same format as INSTALLED_NAMESPACES.

        set_installed_namespaces() must be balanced with unset_installed_namespaces(),
        even if it exits with an exception.

        Primarily used as a receiver of the setting_changed signal in tests.

        This method may trigger new imports, which may add new models to the
        registry of all imported models. They will stay in the registry even
        after unset_installed_namespaces(). Since it isn't possible to replay
        imports safely (e.g. that could lead to registering listeners twice),
        models are registered when they're imported and never removed.
        """
        if not self.ready:
            raise AppRegistryNotReady("App registry isn't ready yet.")
        self.stored_namespace_configs.append(self.namespace_configs)
        self.namespace_configs = {}
        self.apps_ready = self.models_ready = self.loading = self.ready = False
        self.clear_cache()
        self.populate(installed)

    def unset_installed_namespaces(self):
        """Cancel a previous call to set_installed_namespaces()."""
        self.namespace_configs = self.stored_namespace_configs.pop()
        self.apps_ready = self.models_ready = self.ready = True
        self.clear_cache()

    def clear_cache(self):
        """
        Clear all internal caches, for methods that alter the namespace registry.

        This is mostly used in tests.
        """
        self.get_swappable_settings_name.cache_clear()
        # Call expire cache on each model. This will purge
        # the relation tree and the fields cache.
        self.get_models.cache_clear()
        if self.ready:
            # Circumvent self.get_models() to prevent that the cache is
            # refilled. This particularly prevents that an empty value is
            # cached while cloning.
            for namespace_config in self.namespace_configs.values():
                for model in namespace_config.get_models(include_auto_created=True):
                    model._meta._expire_cache()

    def lazy_model_operation(self, function, *model_keys):
        """
        Take a function and a number of ("namespace", "modelname") tuples, and
        when all the corresponding models have been imported and registered,
        call the function with the model classes as its arguments.

        The function passed to this method must accept exactly n models as
        arguments, where n=len(model_keys).
        """
        # Base case: no arguments, just execute the function.
        if not model_keys:
            function()
        # Recursive case: take the head of model_keys, wait for the
        # corresponding model class to be imported and registered, then apply
        # that argument to the supplied function. Pass the resulting partial
        # to lazy_model_operation() along with the remaining model args and
        # repeat until all models are loaded and all arguments are applied.
        else:
            next_model, *more_models = model_keys

            # This will be executed after the class corresponding to next_model
            # has been imported and registered. The `func` attribute provides
            # duck-type compatibility with partials.
            def apply_next_model(model):
                next_function = partial(apply_next_model.func, model)
                self.lazy_model_operation(next_function, *more_models)

            apply_next_model.func = function

            # If the model has already been imported and registered, partially
            # apply it to the function now. If not, add it to the list of
            # pending operations for the model, where it will be executed with
            # the model class as its sole argument once the model is ready.
            try:
                model_class = self.get_registered_model(*next_model)
            except LookupError:
                self._pending_operations[next_model].append(apply_next_model)
            else:
                apply_next_model(model_class)

    def do_pending_operations(self, model):
        """
        Take a newly-prepared model and pass it to each function waiting for
        it. This is called at the very end of Namespaces.register_model().
        """
        key = model._meta.namespace, model._meta.model_name
        for function in self._pending_operations.pop(key, []):
            function(model)


namespaces = Namespaces(installed_namespaces=None)
