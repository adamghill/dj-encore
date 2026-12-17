from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse, JsonResponse
from django.template import engines
from django.urls import path
from rest_framework import serializers
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from benchapp.models import Car

FIELDS = ("id", "uuid", "vin", "owner", "year", "color", "price", "created_at", "updated_at")


def car_detail(request, pk):
    return JsonResponse(Car.objects.values(*FIELDS, "specs").get(pk=pk))


def car_list(request):
    limit = int(request.GET.get("limit", 25))
    rows = list(Car.objects.values(*FIELDS)[:limit])
    return JsonResponse({"count": len(rows), "results": rows})


PAGE = engines["django"].from_string(
    "<html><body><h1>Cars</h1>{{ cars|json_script:'cars-data' }}</body></html>"
)


def car_page(request):
    """A server-rendered page handing its rows to JavaScript with json_script."""
    limit = int(request.GET.get("limit", 100))
    return HttpResponse(PAGE.render({"cars": list(Car.objects.values(*FIELDS)[:limit])}))


urlpatterns = [
    path("cars/<int:pk>", car_detail),
    path("cars", car_list),
    path("page", car_page),
]


# Django REST framework: its JSONRenderer uses its own encoder and, by default
# (UNICODE_JSON), ensure_ascii=False, and a ModelSerializer has already turned datetimes,
# Decimals and UUIDs into strings. Measured as shipped, and with DjangoJSONEncoder.


class CarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Car
        fields = FIELDS


class DjangoEncoderRenderer(JSONRenderer):
    """DRF's renderer with Django's encoder: its output differs from DRF's (DRF keeps
    microseconds and writes Decimal as a float)."""

    encoder_class = DjangoJSONEncoder
    ensure_ascii = True  # UNICODE_JSON = False; with ensure_ascii=False stock's encoder runs


class DrfSerializerList(APIView):
    renderer_classes = [JSONRenderer]

    def get(self, request):
        limit = int(request.GET.get("limit", 1000))
        return Response(CarSerializer(Car.objects.all()[:limit], many=True).data)


class DrfValuesList(APIView):
    renderer_classes = [JSONRenderer]

    def get(self, request):
        limit = int(request.GET.get("limit", 1000))
        return Response(list(Car.objects.values(*FIELDS)[:limit]))


class DrfValuesDjangoEncoder(DrfValuesList):
    renderer_classes = [DjangoEncoderRenderer]


urlpatterns += [
    path("drf/serializer", DrfSerializerList.as_view()),
    path("drf/values", DrfValuesList.as_view()),
    path("drf/values-django-encoder", DrfValuesDjangoEncoder.as_view()),
]
