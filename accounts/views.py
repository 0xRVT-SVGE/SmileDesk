from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import User


def home(request):
    if request.user.role in (User.Role.DENTIST, User.Role.SECRETARY):
        return redirect("/appointments/")
    if request.user.is_staff:
        return redirect("/admin/")
    raise PermissionDenied
