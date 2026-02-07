class _StubField:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs


class Field(_StubField):
    pass


class CharField(Field):
    pass


class TypedChoiceField(Field):
    pass


class NullBooleanField(Field):
    pass


class BooleanField(Field):
    pass


class DateField(Field):
    pass


class DateTimeField(Field):
    pass


class DecimalField(Field):
    pass


class DurationField(Field):
    pass


class EmailField(Field):
    pass


class FilePathField(Field):
    pass


class FloatField(Field):
    pass


class IntegerField(Field):
    pass


class GenericIPAddressField(Field):
    pass


class SlugField(Field):
    pass


class TimeField(Field):
    pass


class URLField(Field):
    pass


class UUIDField(Field):
    pass


class FileField(Field):
    pass


class ImageField(Field):
    pass


class ModelChoiceField(Field):
    pass


class ModelMultipleChoiceField(Field):
    pass


class JSONField(Field):
    pass


class Textarea:
    pass
