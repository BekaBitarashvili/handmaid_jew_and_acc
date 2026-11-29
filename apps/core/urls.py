from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("_styleguide/", views.styleguide, name="styleguide"),
    path("cookies/consent/", views.cookie_consent, name="cookie_consent"),
    path("cookies/settings/", views.cookie_settings, name="cookie_settings"),
]
