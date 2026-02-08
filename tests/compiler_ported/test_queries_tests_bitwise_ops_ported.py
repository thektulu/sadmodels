from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Exists, OuterRef, Q


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_bitwise_ops_ported": NamespaceConfig()},
    )


_configure_runtime()


class School(models.Model):
    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


class Classroom(models.Model):
    name = models.CharField(max_length=20)
    has_blackboard = models.BooleanField(null=True)
    school = models.ForeignKey(School, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


class Tag(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"
        ordering = ["name"]


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)
    tag = models.ForeignKey(Tag, models.SET_NULL, blank=True, null=True)
    negate = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"
        ordering = ["note"]


class Annotation(models.Model):
    name = models.CharField(max_length=10)
    tag = models.ForeignKey(Tag, models.CASCADE)
    notes = models.ManyToManyField(Note, through="AnnotationNote")

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


class AnnotationNote(models.Model):
    annotation = models.ForeignKey(Annotation, on_delete=models.CASCADE)
    note = models.ForeignKey(Note, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


class BaseUser(models.Model):
    annotation = models.ForeignKey(Annotation, models.CASCADE, null=True, blank=True)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


class Task(models.Model):
    title = models.CharField(max_length=10)
    owner = models.ForeignKey(BaseUser, models.CASCADE, related_name="owner")
    creator = models.ForeignKey(BaseUser, models.CASCADE, related_name="creator")
    note = models.ForeignKey(Note, models.CASCADE, null=True, blank=True)

    class Meta:
        namespace = "sadmodels_queries_bitwise_ops_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(School)
        schema_editor.create_model(Classroom)
        schema_editor.create_model(Tag)
        schema_editor.create_model(Note)
        schema_editor.create_model(Annotation)
        schema_editor.create_model(AnnotationNote)
        schema_editor.create_model(BaseUser)
        schema_editor.create_model(Task)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Task)
        schema_editor.delete_model(BaseUser)
        schema_editor.delete_model(AnnotationNote)
        schema_editor.delete_model(Annotation)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Tag)
        schema_editor.delete_model(Classroom)
        schema_editor.delete_model(School)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Task._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(BaseUser._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(AnnotationNote._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Annotation._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Classroom._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(School._meta.db_table)}")


def _seed():
    school = School.objects.create()
    room_1 = Classroom.objects.create(school=school, has_blackboard=False, name="Room 1")
    room_2 = Classroom.objects.create(school=school, has_blackboard=True, name="Room 2")
    room_3 = Classroom.objects.create(school=school, has_blackboard=True, name="Room 3")
    room_4 = Classroom.objects.create(school=school, has_blackboard=False, name="Room 4")

    tag = Tag.objects.create()
    annotation_1 = Annotation.objects.create(tag=tag)
    annotation_2 = Annotation.objects.create(tag=tag)
    note = Note.objects.create(tag=tag)
    AnnotationNote.objects.create(annotation=annotation_1, note=note)
    base_user_1 = BaseUser.objects.create(annotation=annotation_1)
    base_user_2 = BaseUser.objects.create(annotation=annotation_2)
    Task.objects.create(owner=base_user_2, creator=base_user_2, note=note)

    return {
        "school": school,
        "room_1": room_1,
        "room_2": room_2,
        "room_3": room_3,
        "room_4": room_4,
        "annotation_1": annotation_1,
        "base_user_1": base_user_1,
        "base_user_2": base_user_2,
    }


def _ids(qs):
    return set(qs.values_list("id", flat=True))


def test_or_with_rhs_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_or_with_rhs_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=True)
    qs2 = Classroom.objects.filter(has_blackboard=False)[:1]
    assert _ids(qs1 | qs2) == {
        seeded["room_1"].id,
        seeded["room_2"].id,
        seeded["room_3"].id,
    }


def test_or_with_lhs_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_or_with_lhs_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=True)[:1]
    qs2 = Classroom.objects.filter(has_blackboard=False)
    assert _ids(qs1 | qs2) == {
        seeded["room_1"].id,
        seeded["room_2"].id,
        seeded["room_4"].id,
    }


def test_or_with_both_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_or_with_both_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=False)[:1]
    qs2 = Classroom.objects.filter(has_blackboard=True)[:1]
    assert _ids(qs1 | qs2) == {seeded["room_1"].id, seeded["room_2"].id}


def test_or_with_both_slice_and_ordering():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_or_with_both_slice_and_ordering
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=False).order_by("-pk")[:1]
    qs2 = Classroom.objects.filter(has_blackboard=True).order_by("-name")[:1]
    assert _ids(qs1 | qs2) == {seeded["room_3"].id, seeded["room_4"].id}


def test_xor_with_rhs_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_xor_with_rhs_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=True)
    qs2 = Classroom.objects.filter(has_blackboard=False)[:1]
    assert _ids(qs1 ^ qs2) == {
        seeded["room_1"].id,
        seeded["room_2"].id,
        seeded["room_3"].id,
    }


def test_xor_with_lhs_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_xor_with_lhs_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=True)[:1]
    qs2 = Classroom.objects.filter(has_blackboard=False)
    assert _ids(qs1 ^ qs2) == {
        seeded["room_1"].id,
        seeded["room_2"].id,
        seeded["room_4"].id,
    }


def test_xor_with_both_slice():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_xor_with_both_slice
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=False)[:1]
    qs2 = Classroom.objects.filter(has_blackboard=True)[:1]
    assert _ids(qs1 ^ qs2) == {seeded["room_1"].id, seeded["room_2"].id}


def test_xor_with_both_slice_and_ordering():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_xor_with_both_slice_and_ordering
    seeded = _seed()
    qs1 = Classroom.objects.filter(has_blackboard=False).order_by("-pk")[:1]
    qs2 = Classroom.objects.filter(has_blackboard=True).order_by("-name")[:1]
    assert _ids(qs1 ^ qs2) == {seeded["room_3"].id, seeded["room_4"].id}


def test_subquery_aliases():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_subquery_aliases
    seeded = _seed()
    combined = School.objects.filter(pk__isnull=False) & School.objects.filter(
        Exists(
            Classroom.objects.filter(
                has_blackboard=True,
                school=OuterRef("pk"),
            )
        ),
    )
    assert list(combined) == [seeded["school"]]
    nested_combined = School.objects.filter(pk__in=combined.values("pk"))
    assert list(nested_combined) == [seeded["school"]]


def test_conflicting_aliases_during_combine():
    # Port of queries/tests.py::QuerySetBitwiseOperationTests.test_conflicting_aliases_during_combine
    seeded = _seed()
    qs1 = seeded["annotation_1"].baseuser_set.all()
    qs2 = BaseUser.objects.filter(
        Q(owner__note__in=seeded["annotation_1"].notes.all())
        | Q(creator__note__in=seeded["annotation_1"].notes.all())
    )
    assert list(qs1) == [seeded["base_user_1"]]
    assert list(qs2) == [seeded["base_user_2"]]
    assert _ids(qs2 | qs1) == _ids(qs1 | qs2)
    assert _ids(qs2 | qs1) == {seeded["base_user_1"].id, seeded["base_user_2"].id}
