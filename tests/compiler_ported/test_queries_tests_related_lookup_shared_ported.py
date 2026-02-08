from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_related_lookup_shared_ported": NamespaceConfig()},
    )


_configure_runtime()


class ObjectA(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"

    def __iter__(self):
        assert False, "type checking should happen without calling model __iter__"


class ProxyObjectA(ObjectA):
    class Meta:
        proxy = True
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class ChildObjectA(ObjectA):
    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class ObjectB(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.CASCADE)
    num = models.PositiveIntegerField()

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class ProxyObjectB(ObjectB):
    class Meta:
        proxy = True
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class ObjectC(models.Model):
    name = models.CharField(max_length=50, default="")
    objecta = models.ForeignKey(ObjectA, models.SET_NULL, null=True)
    objectb = models.ForeignKey(ObjectB, models.SET_NULL, null=True)
    childobjecta = models.ForeignKey(
        ChildObjectA, models.SET_NULL, null=True, related_name="ca_pk"
    )

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class Order(models.Model):
    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=12, null=True, default="")

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"
        ordering = ("pk",)


class SharedConnection(models.Model):
    data = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class PointerA(models.Model):
    connection = models.ForeignKey(SharedConnection, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class Annotation(models.Model):
    name = models.CharField(max_length=10, default="")

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class Note(models.Model):
    note = models.CharField(max_length=100, default="")

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class BaseUser(models.Model):
    annotation = models.ForeignKey(Annotation, models.CASCADE, null=True, blank=True)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class Task(models.Model):
    title = models.CharField(max_length=10)
    owner = models.ForeignKey(BaseUser, models.CASCADE, related_name="owner")
    creator = models.ForeignKey(BaseUser, models.CASCADE, related_name="creator")
    note = models.ForeignKey(Note, models.CASCADE, null=True, blank=True)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class Staff(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


class StaffUser(BaseUser):
    staff = models.OneToOneField(Staff, models.CASCADE, related_name="user")

    class Meta:
        namespace = "sadmodels_queries_related_lookup_shared_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(ObjectA)
        schema_editor.create_model(ChildObjectA)
        schema_editor.create_model(ObjectB)
        schema_editor.create_model(ObjectC)
        schema_editor.create_model(Order)
        schema_editor.create_model(SharedConnection)
        schema_editor.create_model(PointerA)
        schema_editor.create_model(Annotation)
        schema_editor.create_model(Note)
        schema_editor.create_model(BaseUser)
        schema_editor.create_model(Task)
        schema_editor.create_model(Staff)
        schema_editor.create_model(StaffUser)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(StaffUser)
        schema_editor.delete_model(Staff)
        schema_editor.delete_model(Task)
        schema_editor.delete_model(BaseUser)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Annotation)
        schema_editor.delete_model(PointerA)
        schema_editor.delete_model(SharedConnection)
        schema_editor.delete_model(Order)
        schema_editor.delete_model(ObjectC)
        schema_editor.delete_model(ObjectB)
        schema_editor.delete_model(ChildObjectA)
        schema_editor.delete_model(ObjectA)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(StaffUser._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Staff._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Task._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(BaseUser._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Annotation._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(PointerA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SharedConnection._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Order._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectC._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectB._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ChildObjectA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectA._meta.db_table)}")


@pytest.fixture
def related_lookup_seed():
    oa = ObjectA.objects.create(name="oa")
    poa = ProxyObjectA.objects.get(name="oa")
    coa = ChildObjectA.objects.create(name="coa")
    wrong_type = Order.objects.create(id=oa.pk)
    ob = ObjectB.objects.create(name="ob", objecta=oa, num=oa.pk)
    pob1 = ProxyObjectB.objects.create(name="pob", objecta=oa, num=oa.pk)
    pob = ProxyObjectB.objects.all()
    c = ObjectC.objects.create(childobjecta=coa)
    return {
        "oa": oa,
        "poa": poa,
        "coa": coa,
        "wrong_type": wrong_type,
        "ob": ob,
        "pob1": pob1,
        "pob": pob,
        "c": c,
    }


def test_wrong_type_lookup(related_lookup_seed):
    # Port of queries/tests.py::RelatedLookupTypeTests.test_wrong_type_lookup
    wrong_type = related_lookup_seed["wrong_type"]
    with pytest.raises(ValueError, match='Must be "ObjectA" instance'):
        ObjectB.objects.get(objecta=wrong_type)
    with pytest.raises(ValueError, match='Must be "ObjectA" instance'):
        ObjectB.objects.filter(objecta__in=[wrong_type])
    with pytest.raises(ValueError, match='Must be "ObjectA" instance'):
        ObjectB.objects.filter(objecta=wrong_type)
    with pytest.raises(ValueError, match='Must be "ObjectB" instance'):
        ObjectA.objects.filter(objectb__in=[wrong_type, related_lookup_seed["ob"]])
    with pytest.raises(ValueError, match='Must be "ObjectA" instance'):
        ObjectB.objects.filter(objecta__in=[related_lookup_seed["poa"], related_lookup_seed["ob"]])
    with pytest.raises(ValueError, match='Must be "ChildObjectA" instance'):
        ObjectC.objects.exclude(childobjecta__in=[related_lookup_seed["coa"], related_lookup_seed["ob"]])


def test_wrong_backward_lookup(related_lookup_seed):
    # Port of queries/tests.py::RelatedLookupTypeTests.test_wrong_backward_lookup
    with pytest.raises(ValueError, match='Must be "ObjectB" instance'):
        ObjectA.objects.filter(objectb__in=[related_lookup_seed["oa"], related_lookup_seed["ob"]])
    with pytest.raises(ValueError, match='Must be "ObjectB" instance'):
        ObjectA.objects.exclude(objectb=related_lookup_seed["oa"])
    with pytest.raises(ValueError, match='Must be "ObjectB" instance'):
        ObjectA.objects.get(objectb=related_lookup_seed["wrong_type"])


def test_correct_lookup(related_lookup_seed):
    # Port of queries/tests.py::RelatedLookupTypeTests.test_correct_lookup
    out_a = [related_lookup_seed["oa"]]
    out_b = [related_lookup_seed["ob"], related_lookup_seed["pob1"]]
    out_c = [related_lookup_seed["c"]]

    assert list(ObjectB.objects.filter(objecta=related_lookup_seed["poa"]).order_by("name")) == out_b
    assert list(ObjectA.objects.filter(objectb__in=related_lookup_seed["pob"]).order_by("pk")) == out_a * 2
    assert list(ObjectB.objects.filter(objecta__in=[related_lookup_seed["coa"]])) == []
    assert list(
        ObjectB.objects.filter(objecta__in=[related_lookup_seed["poa"], related_lookup_seed["coa"]]).order_by("name")
    ) == out_b
    assert list(
        ObjectB.objects.filter(objecta__in=iter([related_lookup_seed["poa"], related_lookup_seed["coa"]])).order_by("name")
    ) == out_b
    assert list(ObjectC.objects.exclude(childobjecta=related_lookup_seed["oa"])) == out_c

    # Compatibility check for queryset type checking path.
    qs = ObjectB.objects.filter(objecta__in=ObjectA.objects.all())
    assert qs.query is not None


def test_values_queryset_lookup(related_lookup_seed):
    # Port of queries/tests.py::RelatedLookupTypeTests.test_values_queryset_lookup
    ob = ObjectB.objects.get(name="ob")
    pob = ObjectB.objects.get(name="pob")
    assert list(ObjectB.objects.filter(objecta__in=ObjectB.objects.values_list("num")).order_by("pk")) == [
        ob,
        pob,
    ]


def test_ticket_14056():
    # Port of queries/tests.py::Ticket14056Tests.test_ticket_14056
    SharedConnection.objects.create(data="s1")
    s2 = SharedConnection.objects.create(data="s2")
    SharedConnection.objects.create(data="s3")
    PointerA.objects.create(connection=s2)
    with pytest.raises(
        UnsupportedTranslation, match="Joined/transformed order_by is not supported"
    ):
        list(SharedConnection.objects.order_by("-pointera__connection", "pk"))


def test_ticket_20955():
    # Port of queries/tests.py::Ticket20955Tests.test_ticket_20955
    jack = Staff.objects.create(name="jackstaff")
    jackstaff = StaffUser.objects.create(staff=jack)
    jill = Staff.objects.create(name="jillstaff")
    jillstaff = StaffUser.objects.create(staff=jill)
    task = Task.objects.create(creator=jackstaff, owner=jillstaff, title="task")

    task_get = Task.objects.get(pk=task.pk)
    # Plain traversal works.
    _ = task_get.creator.staffuser.staff
    _ = task_get.owner.staffuser.staff

    qs = Task.objects.select_related("creator__staffuser__staff", "owner__staffuser__staff")
    with pytest.raises(UnsupportedTranslation, match="Only non-select_related selects are supported"):
        list(qs.filter(pk=task.pk))
