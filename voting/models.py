from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.conf import settings


class PersonRole(models.TextChoices):
    VOTER = "voter", "Voter"
    CANDIDATE = "candidate", "Candidate"


class PersonIdentity(models.Model):
    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254)
    role = models.CharField(max_length=9, choices=PersonRole.choices)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=PersonRole.values),
                name="person_identity_valid_role",
            ),
            models.UniqueConstraint(
                Lower("email"),
                name="person_identity_email_case_insensitive_unique",
            ),
        ]

    def __str__(self):
        return f"{self.name} <{self.email}>"


class Voter(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="voter_profile",
    )
    identity = models.OneToOneField(
        PersonIdentity,
        on_delete=models.PROTECT,
        related_name="voter",
    )
    has_voted = models.BooleanField(default=False)

    def __str__(self):
        return self.identity.name


class Candidate(models.Model):
    identity = models.OneToOneField(
        PersonIdentity,
        on_delete=models.PROTECT,
        related_name="candidate",
    )
    party = models.CharField(max_length=150, blank=True)
    votes = models.PositiveIntegerField(default=0, editable=False)

    def __str__(self):
        return self.identity.name


class Vote(models.Model):
    voter = models.ForeignKey(
        Voter,
        on_delete=models.PROTECT,
        related_name="ballots",
    )
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.PROTECT,
        related_name="ballots",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["voter"],
                name="vote_unique_voter",
            ),
        ]

    def __str__(self):
        return f"{self.voter} -> {self.candidate}"
