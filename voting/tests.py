from unittest.mock import patch

from django.db import IntegrityError, transaction
from rest_framework.test import APITestCase

from voting.models import Candidate, PersonIdentity, Vote, Voter
from voting.services import create_candidate, create_voter


class VotingApiTests(APITestCase):
    def post_voter(self, email="voter@example.com", **extra):
        return self.client.post(
            "/voters",
            {
                "name": "Test Voter",
                "email": email,
                **extra,
            },
            format="json",
        )

    def post_candidate(self, email="candidate@example.com", **extra):
        return self.client.post(
            "/candidates",
            {
                "name": "Test Candidate",
                "email": email,
                **extra,
            },
            format="json",
        )

    def post_vote(self, voter_id, candidate_id):
        return self.client.post(
            "/votes",
            {"voter_id": voter_id, "candidate_id": candidate_id},
            format="json",
        )

    def test_registers_voter_and_ignores_client_has_voted_value(self):
        response = self.post_voter(has_voted=True)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Test Voter")
        self.assertEqual(response.data["email"], "voter@example.com")
        self.assertFalse(response.data["has_voted"])
        self.assertEqual(PersonIdentity.objects.get().role, "voter")

    def test_registers_candidate_and_ignores_client_vote_counter(self):
        response = self.post_candidate(party="Example Party", votes=99)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["party"], "Example Party")
        self.assertEqual(response.data["votes"], 0)
        self.assertEqual(PersonIdentity.objects.get().role, "candidate")

    def test_rejects_duplicate_email_case_insensitively(self):
        first = self.post_voter(email="voter@example.com")
        duplicate = self.post_candidate(email="VOTER@example.com")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("email", duplicate.data)
        self.assertEqual(PersonIdentity.objects.count(), 1)

    def test_rejects_duplicate_candidate_email(self):
        first = self.post_candidate(email="candidate@example.com")
        duplicate = self.post_candidate(email="CANDIDATE@example.com")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(Candidate.objects.count(), 1)

    def test_database_enforces_case_insensitive_email_uniqueness(self):
        create_voter(name="Voter", email="voter@example.com")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PersonIdentity.objects.create(
                    name="Candidate",
                    email="VOTER@example.com",
                    role="candidate",
                )

    def test_rejects_invalid_email(self):
        response = self.post_voter(email="not-an-email")

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_casts_vote_and_updates_voter_and_candidate(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data

        response = self.post_vote(voter["id"], candidate["id"])

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Vote.objects.count(), 1)
        self.assertTrue(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 1)

    def test_lists_and_retrieves_voters_candidates_and_votes(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data
        self.post_vote(voter["id"], candidate["id"])

        voter_list = self.client.get("/voters")
        voter_detail = self.client.get(f"/voters/{voter['id']}")
        candidate_list = self.client.get("/candidates")
        candidate_detail = self.client.get(f"/candidates/{candidate['id']}")
        vote_list = self.client.get("/votes")

        self.assertEqual(voter_list.status_code, 200)
        self.assertEqual(voter_list.data[0]["id"], voter["id"])
        self.assertEqual(voter_detail.status_code, 200)
        self.assertEqual(voter_detail.data["id"], voter["id"])
        self.assertEqual(candidate_list.status_code, 200)
        self.assertEqual(candidate_list.data[0]["id"], candidate["id"])
        self.assertEqual(candidate_detail.status_code, 200)
        self.assertEqual(candidate_detail.data["id"], candidate["id"])
        self.assertEqual(vote_list.status_code, 200)
        self.assertEqual(len(vote_list.data), 1)
        self.assertEqual(vote_list.data[0]["voter_id"], voter["id"])

    def test_rejects_second_vote_without_changing_counter(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data
        first = self.post_vote(voter["id"], candidate["id"])

        second = self.post_vote(voter["id"], candidate["id"])

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(Vote.objects.count(), 1)
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 1)

    def test_returns_not_found_for_missing_candidate(self):
        voter = self.post_voter().data

        response = self.post_vote(voter["id"], 9999)

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertEqual(Vote.objects.count(), 0)

    def test_returns_not_found_for_missing_voter(self):
        candidate = self.post_candidate().data

        response = self.post_vote(9999, candidate["id"])

        self.assertEqual(response.status_code, 404)
        self.assertEqual(Vote.objects.count(), 0)

    def test_statistics_calculate_percentages_from_votes(self):
        first_candidate = self.post_candidate(email="first@example.com").data
        second_candidate = self.post_candidate(email="second@example.com").data
        voters = [
            self.post_voter(email=f"voter{number}@example.com").data
            for number in range(1, 4)
        ]
        self.post_vote(voters[0]["id"], first_candidate["id"])
        self.post_vote(voters[1]["id"], first_candidate["id"])
        self.post_vote(voters[2]["id"], second_candidate["id"])

        response = self.client.get("/votes/statistics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_votes"], 3)
        self.assertEqual(response.data["total_voters_voted"], 3)
        statistics = {
            item["candidate_id"]: item for item in response.data["candidates"]
        }
        self.assertEqual(statistics[first_candidate["id"]]["votes"], 2)
        self.assertEqual(statistics[first_candidate["id"]]["percentage"], 66.67)
        self.assertEqual(statistics[second_candidate["id"]]["votes"], 1)
        self.assertEqual(statistics[second_candidate["id"]]["percentage"], 33.33)

    def test_statistics_without_votes_return_zero_percentages(self):
        candidate = self.post_candidate().data
        voter = self.post_voter().data
        Voter.objects.filter(pk=voter["id"]).update(has_voted=True)

        response = self.client.get("/votes/statistics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_votes"], 0)
        self.assertEqual(response.data["total_voters_voted"], 0)
        self.assertEqual(
            response.data["candidates"],
            [
                {
                    "candidate_id": candidate["id"],
                    "name": "Test Candidate",
                    "party": "",
                    "votes": 0,
                    "percentage": 0.0,
                }
            ],
        )

    def test_statistics_with_no_candidates_return_empty_results(self):
        response = self.client.get("/votes/statistics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "total_votes": 0,
                "total_voters_voted": 0,
                "candidates": [],
            },
        )

    def test_statistics_count_vote_rows_not_has_voted(self):
        voted_voter = self.post_voter(email="voted@example.com").data
        flag_only_voter = self.post_voter(email="flag@example.com").data
        candidate = self.post_candidate().data
        self.post_vote(voted_voter["id"], candidate["id"])
        Voter.objects.filter(pk=voted_voter["id"]).update(has_voted=False)
        Voter.objects.filter(pk=flag_only_voter["id"]).update(has_voted=True)

        response = self.client.get("/votes/statistics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_votes"], 1)
        self.assertEqual(response.data["total_voters_voted"], 1)

    def test_cannot_delete_voter_or_candidate_with_votes(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data
        self.post_vote(voter["id"], candidate["id"])

        voter_response = self.client.delete(f"/voters/{voter['id']}")
        candidate_response = self.client.delete(
            f"/candidates/{candidate['id']}"
        )

        self.assertEqual(voter_response.status_code, 409)
        self.assertEqual(candidate_response.status_code, 409)
        self.assertTrue(Voter.objects.filter(pk=voter["id"]).exists())
        self.assertTrue(Candidate.objects.filter(pk=candidate["id"]).exists())
        self.assertEqual(Vote.objects.count(), 1)

    def test_deleting_unrelated_records_also_deletes_their_identity(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data

        voter_response = self.client.delete(f"/voters/{voter['id']}")
        candidate_response = self.client.delete(
            f"/candidates/{candidate['id']}"
        )

        self.assertEqual(voter_response.status_code, 204)
        self.assertEqual(candidate_response.status_code, 204)
        self.assertEqual(PersonIdentity.objects.count(), 0)

    def test_vote_unique_constraint_exists_in_database(self):
        voter = create_voter(name="Voter", email="voter@example.com")
        candidate = create_candidate(
            name="Candidate",
            email="candidate@example.com",
        )
        Vote.objects.create(voter=voter, candidate=candidate)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Vote.objects.create(voter=voter, candidate=candidate)

    def test_vote_transaction_rolls_back_all_related_updates(self):
        voter = self.post_voter().data
        candidate = self.post_candidate().data
        self.client.raise_request_exception = False

        with patch(
            "voting.services.Candidate.objects.filter",
            side_effect=RuntimeError("simulated counter update failure"),
        ):
            response = self.post_vote(voter["id"], candidate["id"])

        self.assertEqual(response.status_code, 500)
        self.assertEqual(Vote.objects.count(), 0)
        self.assertFalse(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 0)
