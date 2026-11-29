from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CoreConfig(AppConfig):
    name = "apps.core"
    verbose_name = _("Core")

    def ready(self) -> None:
        from . import checks, georgian  # noqa: F401  (checks register themselves)

        georgian.install()

        from django.contrib import admin

        from .admin_security import AdminLoginForm, connect_signals

        admin.site.login_form = AdminLoginForm
        connect_signals()
