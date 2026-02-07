from sadmodels.extracted.django.utils.version import get_version

VERSION = (6, 1, 0, "alpha", 0)

__version__ = get_version(VERSION)


def setup(set_prefix=True):
    """
    Configure the settings (this happens as a side effect of accessing the
    first setting), configure logging and populate the namespace registry.
    Set the thread-local urlresolvers script prefix if `set_prefix` is True.
    """
    from sadmodels.extracted.django.namespaces import namespaces
    from sadmodels.extracted.django.conf import settings
    try:
        from sadmodels.extracted.django.utils.log import configure_logging
    except (ModuleNotFoundError, ImportError):
        configure_logging = None

    # In sharp-cut ORM mode, `urls` may be pruned.
    try:
        from sadmodels.extracted.django.urls import set_script_prefix
    except ModuleNotFoundError:
        set_script_prefix = None

    if configure_logging is not None:
        configure_logging(settings.LOGGING_CONFIG, settings.LOGGING)
    if set_prefix and set_script_prefix is not None:
        set_script_prefix(
            "/" if settings.FORCE_SCRIPT_NAME is None else settings.FORCE_SCRIPT_NAME
        )
    namespaces.populate(settings.INSTALLED_NAMESPACES)
