from rest_framework.permissions import BasePermission

from accounts.models import User


class IsOrganizer(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.role == User.Role.ORGANIZER