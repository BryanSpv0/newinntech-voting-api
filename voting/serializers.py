from rest_framework import serializers
from rest_framework.exceptions import NotFound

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


class VoteSerializer(serializers.ModelSerializer):
    voter_id = serializers.IntegerField(min_value=1)
    candidate_id = serializers.IntegerField(min_value=1)

    class Meta:
        model = Vote
        fields = ["id", "voter_id", "candidate_id", "created_at"]
        read_only_fields = ["id", "created_at"]

    def create(self, validated_data):
        try:
            return cast_vote(**validated_data)
        except VoterAlreadyVoted as error:
            raise ConflictError(
                {"voter_id": "This voter has already voted."}
            ) from error
        except VoterNotFound as error:
            raise NotFound("Voter not found.") from error
        except CandidateNotFound as error:
            raise NotFound("Candidate not found.") from error
