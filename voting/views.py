from django.db.models import Count
from django.db.models.deletion import ProtectedError
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.permissions import SAFE_METHODS, AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from voting.exceptions import ConflictError
from voting.models import Candidate, Vote, Voter
from voting.permissions import IsLinkedVoter
from voting.serializers import (
    CandidateSerializer,
    EmailTokenObtainPairSerializer,
    VoteSerializer,
    VoterRegistrationSerializer,
    VoterSerializer,
)
from voting.services import delete_candidate, delete_voter


class VoterRegistrationView(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = VoterRegistrationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        voter = serializer.save()
        return Response(VoterSerializer(voter).data, status=201)


class EmailTokenObtainPairView(TokenObtainPairView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = EmailTokenObtainPairSerializer


class VoterMeView(APIView):
    permission_classes = [IsLinkedVoter]

    def get(self, request):
        voter = Voter.objects.select_related("identity").get(user=request.user)
        return Response(VoterSerializer(voter).data)


class VoterListCreateView(generics.ListCreateAPIView):
    queryset = Voter.objects.select_related("identity").order_by("id")
    serializer_class = VoterSerializer
    permission_classes = [IsAdminUser]


class VoterDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        try:
            voter = Voter.objects.select_related("identity").get(pk=pk)
        except Voter.DoesNotExist as error:
            raise NotFound("Voter not found.") from error
        return Response(VoterSerializer(voter).data)

    def delete(self, request, pk):
        try:
            delete_voter(pk)
        except Voter.DoesNotExist as error:
            raise NotFound("Voter not found.") from error
        except ProtectedError as error:
            raise ConflictError(
                {"detail": "A voter with a recorded vote cannot be deleted."}
            ) from error
        return Response(status=204)


class CandidateListCreateView(generics.ListCreateAPIView):
    queryset = Candidate.objects.select_related("identity").order_by("id")
    serializer_class = CandidateSerializer

    def get_permissions(self):
        permission_classes = (
            [AllowAny]
            if self.request.method in SAFE_METHODS
            else [IsAdminUser]
        )
        return [permission() for permission in permission_classes]


class CandidateDetailView(APIView):
    def get_permissions(self):
        permission_classes = (
            [AllowAny]
            if self.request.method in SAFE_METHODS
            else [IsAdminUser]
        )
        return [permission() for permission in permission_classes]

    def get(self, request, pk):
        try:
            candidate = Candidate.objects.select_related("identity").get(pk=pk)
        except Candidate.DoesNotExist as error:
            raise NotFound("Candidate not found.") from error
        return Response(CandidateSerializer(candidate).data)

    def delete(self, request, pk):
        try:
            delete_candidate(pk)
        except Candidate.DoesNotExist as error:
            raise NotFound("Candidate not found.") from error
        except ProtectedError as error:
            raise ConflictError(
                {
                    "detail": (
                        "A candidate with recorded votes cannot be deleted."
                    )
                }
            ) from error
        return Response(status=204)


class VoteListCreateView(generics.ListCreateAPIView):
    queryset = Vote.objects.select_related(
        "voter__identity",
        "candidate__identity",
    ).order_by("id")
    serializer_class = VoteSerializer

    def get_permissions(self):
        permission_classes = (
            [IsAdminUser]
            if self.request.method in SAFE_METHODS
            else [IsLinkedVoter]
        )
        return [permission() for permission in permission_classes]


class VoteStatisticsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        candidates = list(
            Candidate.objects.select_related("identity")
            .annotate(vote_total=Count("ballots"))
            .order_by("id")
        )
        total_votes = sum(candidate.vote_total for candidate in candidates)
        total_voters_voted = Vote.objects.aggregate(
            total_voters_voted=Count("voter_id", distinct=True)
        )["total_voters_voted"]

        results = [
            {
                "candidate_id": candidate.id,
                "name": candidate.identity.name,
                "party": candidate.party,
                "votes": candidate.vote_total,
                "percentage": (
                    round(candidate.vote_total * 100 / total_votes, 2)
                    if total_votes
                    else 0.0
                ),
            }
            for candidate in candidates
        ]
        return Response(
            {
                "total_votes": total_votes,
                "total_voters_voted": total_voters_voted,
                "candidates": results,
            }
        )
