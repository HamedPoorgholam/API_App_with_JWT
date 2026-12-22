from rest_framework.permissions import SAFE_METHODS, BasePermission

from integrations.models import Partner


class IsAdminOrReadOnly(BasePermission):
    """Allow read-only access to authenticated users; writes require admin/staff."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return bool(request.user and request.user.is_staff)


class IsPartnerAuthenticated(BasePermission):
    """Allows access only when PartnerAPIKeyAuthentication succeeded."""

    def has_permission(self, request, view):
        return isinstance(request.auth, Partner)
