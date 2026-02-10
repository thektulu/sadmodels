from sadmodels import NamespaceConfig
from sadmodels.extracted.django.db import models

__sadnamespace__ = "migdemo"


class MigdemoConfig(NamespaceConfig):
    migrations_module = "migrations_demo.project_migrations.migdemo"


__sadconfig__ = MigdemoConfig


class Entry(models.Model):
    title = models.CharField(max_length=120)
    done = models.BooleanField(default=False)
    priority = models.IntegerField(default=0)
