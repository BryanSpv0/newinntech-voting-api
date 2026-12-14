from django.db.models import Count
from django.db.models.deletion import ProtectedError
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from voting.exceptions import ConflictError
from voting.models import Candidate, Vote, Voter
from voting.serializers import CandidateSerializer, VoteSerializer, VoterSerializer
from voting.services import delete_candidate, delete_voter


class VoterListCreateView(generics.ListCreateAPIView):
    queryset = Voter.objects.select_related("identity").order_by("id")
    serializer_class = VoterSerializer


class VoterDetailView(APIView):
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


class CandidateDetailView(APIView):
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


class VoteStatisticsView(APIView):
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
