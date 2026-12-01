from django.urls import path

from . import views

app_name = "pages"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("commission/", views.commission, name="commission"),
    path("account/", views.account, name="account"),
    path("terms/", views.legal_page, {"key": "terms"}, name="terms"),
    path("privacy/", views.legal_page, {"key": "privacy"}, name="privacy"),
    path("shipping-returns/", views.legal_page, {"key": "shipping_returns"}, name="shipping"),
    path("faq/", views.faq, name="faq"),
    path("cookies/", views.legal_page, {"key": "cookies"}, name="cookies"),
]
