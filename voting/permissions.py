from rest_framework.permissions import BasePermission

from voting.models import Voter


class IsLinkedVoter(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and Voter.objects.filter(user_id=request.user.pk).exists()
        )
