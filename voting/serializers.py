from collections.abc import Mapping
import uuid

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from voting.exceptions import ConflictError
from voting.models import Candidate, PersonIdentity, Vote, Voter
from voting.services import (
    CandidateNotFound,
    IdentityAlreadyExists,
    VoterAlreadyVoted,
    VoterNotFound,
    cast_vote,
    create_candidate,
    create_voter,
)


class VoterSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="identity.name", max_length=150)
    email = serializers.EmailField(source="identity.email", max_length=254)
    has_voted = serializers.BooleanField(read_only=True)

    class Meta:
        model = Voter
        fields = ["id", "name", "email", "has_voted"]
        read_only_fields = ["id", "has_voted"]

    def validate_email(self, value):
        normalized_email = value.strip().lower()
        if PersonIdentity.objects.filter(email__iexact=normalized_email).exists():
            raise ConflictError(
                {"email": "This email is already registered."}
            )
        return normalized_email

    def create(self, validated_data):
        identity_data = validated_data.pop("identity")
        try:
            return create_voter(**identity_data)
        except IdentityAlreadyExists as error:
            raise ConflictError(
                {"email": "This email is already registered."}
            ) from error


class CandidateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="identity.name", max_length=150)
    email = serializers.EmailField(source="identity.email", max_length=254)
    votes = serializers.IntegerField(read_only=True)

    class Meta:
        model = Candidate
        fields = ["id", "name", "email", "party", "votes"]
        read_only_fields = ["id", "votes"]

    def validate_email(self, value):
        normalized_email = value.strip().lower()
        if PersonIdentity.objects.filter(email__iexact=normalized_email).exists():
            raise ConflictError(
                {"email": "This email is already registered."}
            )
        return normalized_email

    def create(self, validated_data):
        identity_data = validated_data.pop("identity")
        try:
            return create_candidate(**identity_data, **validated_data)
        except IdentityAlreadyExists as error:
            raise ConflictError(
                {"email": "This email is already registered."}
            ) from error


class VoterRegistrationSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def validate_email(self, value):
        normalized_email = value.strip().lower()
        user_model = get_user_model()
        if (
            PersonIdentity.objects.filter(
                email__iexact=normalized_email
            ).exists()
            or user_model.objects.filter(email__iexact=normalized_email).exists()
        ):
            raise ConflictError({"email": "This email is already registered."})
        return normalized_email

    def validate(self, attrs):
        user_model = get_user_model()
        user = user_model(
            username=uuid.uuid4().hex,
            email=attrs["email"],
            first_name=attrs["name"],
        )
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error
        return attrs

    def create(self, validated_data):
        user_model = get_user_model()
        email = validated_data["email"]
        try:
            with transaction.atomic():
                user = user_model.objects.create_user(
                    username=uuid.uuid4().hex,
                    email=email,
                    password=validated_data["password"],
                    first_name=validated_data["name"],
                )
                return create_voter(
                    name=validated_data["name"],
                    email=email,
                    user=user,
                )
        except IdentityAlreadyExists as error:
            raise ConflictError(
                {"email": "This email is already registered."}
            ) from error
        except IntegrityError as error:
            if (
                PersonIdentity.objects.filter(email__iexact=email).exists()
                or user_model.objects.filter(email__iexact=email).exists()
            ):
                raise ConflictError(
                    {"email": "This email is already registered."}
                ) from error
            raise


class EmailTokenObtainPairSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        user_model = get_user_model()
        email = attrs["email"].strip().lower()
        users = list(user_model.objects.filter(email__iexact=email)[:2])
        if len(users) != 1:
            raise AuthenticationFailed("Invalid email or password.")

        user_record = users[0]
        user = authenticate(
            request=self.context.get("request"),
            username=user_record.get_username(),
            password=attrs["password"],
        )
        if user is None or not user.is_active:
            raise AuthenticationFailed("Invalid email or password.")

        refresh = RefreshToken.for_user(user)
        return {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }


class VoteSerializer(serializers.ModelSerializer):
    voter_id = serializers.IntegerField(read_only=True)
    candidate_id = serializers.IntegerField(min_value=1)

    class Meta:
        model = Vote
        fields = ["id", "voter_id", "candidate_id", "created_at"]
        read_only_fields = ["id", "created_at"]

    def to_internal_value(self, data):
        if isinstance(data, Mapping) and "voter_id" in data:
            raise ValidationError(
                {"voter_id": "The voter is determined by the access token."}
            )
        return super().to_internal_value(data)

    def create(self, validated_data):
        try:
            voter_id = self.context["request"].user.voter_profile.pk
            return cast_vote(
                voter_id=voter_id,
                candidate_id=validated_data["candidate_id"],
            )
        except VoterAlreadyVoted as error:
            raise ConflictError(
                {"voter_id": "This voter has already voted."}
            ) from error
        except VoterNotFound as error:
            raise NotFound("Voter not found.") from error
        except CandidateNotFound as error:
            raise NotFound("Candidate not found.") from error
