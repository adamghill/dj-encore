from django.core.serializers.json import DjangoJSONEncoder
from django.db import models


class Car(models.Model):
    """An API-shaped row: the six Django types JSON responses hit most, and a JSONField."""

    uuid = models.UUIDField()
    vin = models.CharField(max_length=20)
    owner = models.CharField(max_length=100)
    year = models.IntegerField()
    color = models.CharField(max_length=20)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    specs = models.JSONField(encoder=DjangoJSONEncoder, default=dict)

    class Meta:
        app_label = "benchapp"
