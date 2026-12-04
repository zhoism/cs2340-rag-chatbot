from django.urls import path

from . import views
from .performance import performance_dashboard

urlpatterns = [
    path("", views.index, name="index"),
    path("api/ask", views.ask, name="ask"),
    path("manage/performance/", performance_dashboard, name="performance_dashboard"),
]
