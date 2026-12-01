from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group, User
from django.http import HttpRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice
from modeltranslation.admin import TabbedTranslationAdmin
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .admin_base import BaseModelAdmin
from .models import SiteSettings

# Re-register auth models with unfold styling.
admin.site.unregister(User)
admin.site.unregister(Group)

# Two-step sign-in devices are not managed in the admin: django-otp's pages would show any
# account's QR code (its secret) to a superuser. Each person sets up their own; a lost
# phone is reset on the server with `manage.py reset_2fa` (the owner is emailed).
for model in (TOTPDevice, StaticDevice):
    if admin.site.is_registered(model):
        admin.site.unregister(model)
# Sign-in attempts and lockouts: read-only lists in the admin's look.
for model in (AccessAttempt, AccessLog, AccessFailureLog):
    if admin.site.is_registered(model):
        admin.site.unregister(model)


@admin.register(User)
class UserAdmin(DjangoUserAdmin, BaseModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    list_display = ("username", "email", "first_name", "last_name", "is_staff", "two_factor")

    @display(description=_("two-step sign-in"), boolean=True)
    def two_factor(self, obj: User) -> bool:
        return TOTPDevice.objects.filter(user=obj, confirmed=True).exists()


class ReadOnlyAdmin(BaseModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AccessAttempt)
class AccessAttemptAdmin(ReadOnlyAdmin):
    """Current failed sign-ins (a locked username + IP shows here until it cools off;
    deleting the row lifts the lock early)."""

    list_display = ("username", "ip_address", "failures_since_start", "attempt_time")
    search_fields = ("username", "ip_address")

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(AccessLog)
class AccessLogAdmin(ReadOnlyAdmin):
    """Successful sign-ins and sign-outs."""

    list_display = ("username", "ip_address", "attempt_time", "logout_time")
    search_fields = ("username", "ip_address")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Group)
class GroupAdmin(DjangoGroupAdmin, BaseModelAdmin):
    pass


@admin.register(SiteSettings)
class SiteSettingsAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    fieldsets = (
        (
            _("Brand"),
            {"fields": ("brand_name", "logo", "og_image", "intro_text", "announcement_bar")},
        ),
        (
            _("Contact"),
            {
                "fields": (
                    "contact_phone",
                    "contact_email",
                    "contact_address",
                    "contact_auto_reply_note",
                    "commission_auto_reply_note",
                )
            },
        ),
        (
            _("Social"),
            {"fields": ("instagram_url", "pinterest_url", "facebook_url", "tiktok_url")},
        ),
        (_("Legal entity"), {"fields": ("legal_entity_name", "legal_entity_id")}),
        (_("Shipping & gift wrap"), {"fields": ("free_shipping_threshold", "gift_wrap_price")}),
        (
            _("Owner notifications"),
            {"fields": ("owner_notification_email", "owner_notification_phone")},
        ),
        (_("Maintenance"), {"fields": ("maintenance_mode",)}),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    def changelist_view(self, request: HttpRequest, extra_context=None):
        # A singleton has no list: go straight to its edit form.
        obj = SiteSettings.load()
        return HttpResponseRedirect(reverse("admin:core_sitesettings_change", args=[obj.pk]))
