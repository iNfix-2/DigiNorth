from django.conf import settings
from django.shortcuts import render


class MaintenanceModeMiddleware:
    """Show a temporary public holding page without restricting administration."""

    allowed_prefixes = ('/dashboard/', '/admin/', '/static/', '/media/')
    allowed_paths = ('/under-construction/', '/robots.txt')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            settings.MAINTENANCE_MODE
            and not request.path.startswith(self.allowed_prefixes)
            and request.path not in self.allowed_paths
        ):
            return render(request, 'under_construction.html', status=503)
        return self.get_response(request)


class CorsMiddleware:
    """
    Lightweight CORS middleware allowing the Next.js frontend to query API
    endpoints. The dashboard also uses this middleware's process_view hook to
    apply the simplified single-admin access model.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        """Give every authenticated staff admin full Command Centre access.

        The legacy dashboard views are still decorated with role-based checks.
        DigiNorth now uses one administrator access level, so for Command Centre
        requests we treat any authenticated staff account as a full admin for
        the lifetime of that request. This avoids role-specific lockouts without
        changing public-site permissions or permanently mutating user records.
        """
        user = getattr(request, "user", None)
        if (
            request.path.startswith("/dashboard/command/")
            and user is not None
            and user.is_authenticated
            and user.is_staff
            and user.is_active
        ):
            user.is_superuser = True
        return None

    def __call__(self, request):
        if request.method == "OPTIONS" and request.path.startswith("/api/"):
            from django.http import HttpResponse

            response = HttpResponse()
            response["Access-Control-Allow-Origin"] = "*"
            response["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
            response["Access-Control-Allow-Headers"] = "Content-Type, X-CSRFToken, Authorization"
            return response

        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response["Access-Control-Allow-Origin"] = "*"
            response["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
            response["Access-Control-Allow-Headers"] = "Content-Type, X-CSRFToken, Authorization"
        return response
