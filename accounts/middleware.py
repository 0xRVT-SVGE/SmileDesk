from django.core.exceptions import PermissionDenied


class AdminAccessMiddleware:
    """Refuse l'accès à /admin/ en 403 aux utilisateurs connectés non staff."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.path.startswith("/admin/")
            and request.user.is_authenticated
            and not request.user.is_staff
        ):
            raise PermissionDenied
        return self.get_response(request)
