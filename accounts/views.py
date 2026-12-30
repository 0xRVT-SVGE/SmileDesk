from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.forms.utils import ErrorDict
from django.shortcuts import redirect
from django.urls import reverse_lazy

from .forms import StyledPasswordChangeForm
from .models import User
from .services import (
    get_client_ip,
    is_login_blocked,
    record_login_failure,
    reset_login_failures,
)

LOCKOUT_ERROR_MESSAGE = (
    "Trop de tentatives de connexion échouées. "
    "Veuillez réessayer dans 15 minutes."
)


class RateLimitedLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")
        ip = get_client_ip(request)
        if is_login_blocked(username, ip):
            form = self.form_class(
                request=request,
                initial={"username": username},
            )
            form._errors = ErrorDict(
                {NON_FIELD_ERRORS: form.error_class([LOCKOUT_ERROR_MESSAGE])}
            )
            return self.render_to_response(
                self.get_context_data(form=form),
                status=429,
            )
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        reset_login_failures(
            self.request.POST.get("username", ""),
            get_client_ip(self.request),
        )
        return super().form_valid(form)

    def form_invalid(self, form):
        username = self.request.POST.get("username", "")
        if username.strip():
            record_login_failure(username, get_client_ip(self.request))
        return super().form_invalid(form)


class AccountPasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:home")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Votre mot de passe a été modifié.")
        return response


def home(request):
    if request.user.role in (User.Role.DENTIST, User.Role.SECRETARY):
        return redirect("/appointments/")
    if request.user.is_staff:
        return redirect("/admin/")
    raise PermissionDenied
