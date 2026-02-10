"""
Sharp-cut translation layer for sadmodels ORM mode.

Internationalization catalogs are pruned; translation helpers are identity/no-op.
"""

from contextlib import ContextDecorator
from decimal import ROUND_UP, Decimal

from sadmodels.extracted.django.utils.functional import lazy
from sadmodels.extracted.django.utils.regex_helper import _lazy_re_compile

__all__ = [
    "activate",
    "deactivate",
    "override",
    "deactivate_all",
    "get_language",
    "get_language_from_request",
    "get_language_info",
    "get_language_bidi",
    "check_for_language",
    "to_language",
    "to_locale",
    "templatize",
    "gettext",
    "gettext_lazy",
    "gettext_noop",
    "ngettext",
    "ngettext_lazy",
    "pgettext",
    "pgettext_lazy",
    "npgettext",
    "npgettext_lazy",
]


class TranslatorCommentWarning(SyntaxWarning):
    pass


_ACTIVE_LANGUAGE = "en-us"


def gettext_noop(message):
    return message


def gettext(message):
    return message


def ngettext(singular, plural, number):
    return singular if number == 1 else plural


def pgettext(context, message):
    del context
    return message


def npgettext(context, singular, plural, number):
    del context
    return ngettext(singular, plural, number)


gettext_lazy = lazy(gettext, str)
pgettext_lazy = lazy(pgettext, str)


def lazy_number(func, resultclass, number=None, **kwargs):
    if isinstance(number, int):
        kwargs["number"] = number
        proxy = lazy(func, resultclass)(**kwargs)
    else:
        original_kwargs = kwargs.copy()

        class NumberAwareString(resultclass):
            def __bool__(self):
                return bool(kwargs["singular"])

            def _get_number_value(self, values):
                try:
                    return values[number]
                except KeyError as exc:
                    raise KeyError(
                        "Your dictionary lacks key '%s'. Please provide it." % number
                    ) from exc

            def _translate(self, number_value):
                kwargs["number"] = number_value
                return func(**kwargs)

            def format(self, *args, **kwargs):
                number_value = (
                    self._get_number_value(kwargs) if kwargs and number else args[0]
                )
                return self._translate(number_value).format(*args, **kwargs)

            def __mod__(self, rhs):
                if isinstance(rhs, dict) and number:
                    number_value = self._get_number_value(rhs)
                else:
                    number_value = rhs
                translated = self._translate(number_value)
                try:
                    translated %= rhs
                except TypeError:
                    pass
                return translated

        proxy = lazy(lambda **kwargs: NumberAwareString(), NumberAwareString)(**kwargs)
        proxy.__reduce__ = lambda: (
            _lazy_number_unpickle,
            (func, resultclass, number, original_kwargs),
        )
    return proxy


def _lazy_number_unpickle(func, resultclass, number, kwargs):
    return lazy_number(func, resultclass, number=number, **kwargs)


def ngettext_lazy(singular, plural, number=None):
    return lazy_number(ngettext, str, singular=singular, plural=plural, number=number)


def npgettext_lazy(context, singular, plural, number=None):
    return lazy_number(
        npgettext, str, context=context, singular=singular, plural=plural, number=number
    )


def activate(language):
    global _ACTIVE_LANGUAGE
    _ACTIVE_LANGUAGE = language
    return None


def deactivate():
    return None


class override(ContextDecorator):
    def __init__(self, language, deactivate=False):
        self.language = language
        self.deactivate = deactivate

    def __enter__(self):
        self.old_language = get_language()
        if self.language is not None:
            activate(self.language)
        elif self.deactivate:
            deactivate_all()

    def __exit__(self, exc_type, exc_value, traceback):
        del exc_type, exc_value, traceback
        if self.old_language is None:
            deactivate_all()
        elif self.deactivate:
            deactivate()
        else:
            activate(self.old_language)


def get_language():
    return _ACTIVE_LANGUAGE


def get_language_bidi():
    return False


def check_for_language(lang_code):
    return isinstance(lang_code, str) and bool(lang_code)


def to_language(locale):
    p = locale.find("_")
    if p >= 0:
        return locale[:p].lower() + "-" + locale[p + 1 :].lower()
    return locale.lower()


def to_locale(language):
    lang, _, country = language.lower().partition("-")
    if not country:
        return language[:3].lower() + language[3:]
    country, _, tail = country.partition("-")
    country = country.title() if len(country) > 2 else country.upper()
    if tail:
        country += "-" + tail
    return lang + "_" + country


def get_language_from_request(request, check_path=False):
    del request, check_path
    return get_language()


def get_language_from_path(path):
    del path
    return get_language()


def get_supported_language_variant(lang_code, *, strict=False):
    del strict
    return lang_code or get_language()


def templatize(src, **kwargs):
    del kwargs
    return src


def deactivate_all():
    return None


def get_language_info(lang_code):
    from sadmodels.extracted.django.conf.locale import LANG_INFO

    try:
        info = LANG_INFO[lang_code]
    except KeyError:
        generic_lang_code = lang_code.split("-")[0]
        info = LANG_INFO.get(generic_lang_code)
        if info is None:
            raise KeyError("Unknown language code %s." % lang_code)
    info = dict(info)
    if "name" in info:
        info["name_translated"] = gettext_lazy(info["name"])
    return info


trim_whitespace_re = _lazy_re_compile(r"\s*\n\s*")


def trim_whitespace(s):
    return trim_whitespace_re.sub(" ", s.strip())


def round_away_from_one(value):
    return int(Decimal(value - 1).quantize(Decimal("0"), rounding=ROUND_UP)) + 1
