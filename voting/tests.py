import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from voting.models import Candidate, PersonIdentity, Vote, Voter
from voting.services import (
    VoterNotFound,
    cast_vote,
    create_candidate,
    create_voter,
)


class VotingApiTests(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username=f"admin-{uuid.uuid4().hex}",
            email=self.email("admin"),
            password="Secure-test-Password-93!",
            is_staff=True,
        )
        self.client.force_authenticate(user=self.admin)

    def email(self, prefix):
        return f"{prefix}-{uuid.uuid4().hex}@example.com"

    def post_voter(self, email=None, **extra):
        return self.client.post(
            "/voters",
            {
                "name": "Test Voter",
                "email": email or self.email("voter"),
                **extra,
            },
            format="json",
        )

    def post_candidate(self, email=None, **extra):
        return self.client.post(
            "/candidates",
            {
                "name": "Test Candidate",
                "email": email or self.email("candidate"),
                **extra,
            },
            format="json",
        )

    def register_voter(self, email=None, name="Registered Voter"):
        email = email or self.email("registered-voter")
        password = "Secure-test-Password-93!"
        client = APIClient()
        response = client.post(
            "/auth/register",
            {"name": name, "email": email, "password": password},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        token_response = client.post(
            "/auth/token",
            {"email": email, "password": password},
            format="json",
        )
        self.assertEqual(token_response.status_code, 200, token_response.data)
        return response.data, token_response.data["access"]

    def post_vote(self, access_token, candidate_id, **extra):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        return client.post(
            "/votes",
            {"candidate_id": candidate_id, **extra},
            format="json",
        )

    def find_listed_item(self, path, item_id):
        page = 1
        while True:
            response = self.client.get(
                path,
                {"page": page, "page_size": 100},
            )
            self.assertEqual(response.status_code, 200)
            for item in response.data["results"]:
                if item["id"] == item_id:
                    return item
            if response.data["next"] is None:
                return None
            page += 1

    def vote_totals(self):
        return Vote.objects.aggregate(
            total_votes=Count("pk"),
            total_voters_voted=Count("voter_id", distinct=True),
        )

    def test_registers_voter_and_ignores_client_has_voted_value(self):
        email = self.email("admin-created")
        response = self.post_voter(email=email, has_voted=True)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Test Voter")
        self.assertEqual(response.data["email"], email)
        self.assertFalse(response.data["has_voted"])
        self.assertEqual(
            PersonIdentity.objects.get(email=email).role,
            "voter",
        )

    def test_registers_candidate_and_ignores_client_vote_counter(self):
        email = self.email("candidate")
        response = self.post_candidate(
            email=email,
            party="Example Party",
            votes=99,
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["party"], "Example Party")
        self.assertEqual(response.data["votes"], 0)
        self.assertEqual(
            PersonIdentity.objects.get(email=email).role,
            "candidate",
        )

    def test_public_registration_creates_user_and_linked_voter(self):
        email = self.email("register")
        client = APIClient()

        response = client.post(
            "/auth/register",
            {
                "name": "Registered Voter",
                "email": email.upper(),
                "password": "Secure-test-Password-93!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        user = get_user_model().objects.get(email=email)
        voter = Voter.objects.get(pk=response.data["id"])
        self.assertEqual(response.data["email"], email)
        self.assertEqual(voter.user_id, user.pk)
        self.assertTrue(user.check_password("Secure-test-Password-93!"))

    def test_registration_rejects_bad_password_and_duplicate_identity(self):
        client = APIClient()
        invalid_password = client.post(
            "/auth/register",
            {
                "name": "Registered Voter",
                "email": self.email("weak-password"),
                "password": "12345678",
            },
            format="json",
        )
        email = self.email("already-candidate")
        self.post_candidate(email=email)
        duplicate = client.post(
            "/auth/register",
            {
                "name": "Registered Voter",
                "email": email.upper(),
                "password": "Secure-test-Password-93!",
            },
            format="json",
        )

        self.assertEqual(invalid_password.status_code, 400)
        self.assertIn("password", invalid_password.data)
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("email", duplicate.data)

    def test_registration_rolls_back_account_when_voter_creation_fails(self):
        email = self.email("atomic-registration")
        client = APIClient()
        client.raise_request_exception = False
        create_voter_record = Voter.objects.create

        def create_then_fail(*args, **kwargs):
            create_voter_record(*args, **kwargs)
            raise RuntimeError("simulated voter persistence failure")

        with patch(
            "voting.services.Voter.objects.create",
            side_effect=create_then_fail,
        ):
            response = client.post(
                "/auth/register",
                {
                    "name": "Registered Voter",
                    "email": email,
                    "password": "Secure-test-Password-93!",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(
            get_user_model().objects.filter(email__iexact=email).exists()
        )
        self.assertFalse(
            PersonIdentity.objects.filter(email__iexact=email).exists()
        )
        self.assertFalse(
            Voter.objects.filter(identity__email__iexact=email).exists()
        )

    def test_login_uses_email_and_refreshes_access_token(self):
        voter, access_token = self.register_voter()
        voter_model = Voter.objects.get(pk=voter["id"])
        user = voter_model.user
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        profile = client.get("/voters/me")
        token_response = APIClient().post(
            "/auth/token",
            {"email": user.email.upper(), "password": "Secure-test-Password-93!"},
            format="json",
        )
        refreshed = APIClient().post(
            "/auth/token/refresh",
            {"refresh": token_response.data["refresh"]},
            format="json",
        )

        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data["id"], voter["id"])
        self.assertEqual(token_response.status_code, 200)
        self.assertIn("access", token_response.data)
        self.assertIn("refresh", token_response.data)
        access = AccessToken(token_response.data["access"])
        refresh = RefreshToken(token_response.data["refresh"])
        self.assertEqual(access["exp"] - access["iat"], 15 * 60)
        self.assertEqual(refresh["exp"] - refresh["iat"], 24 * 60 * 60)
        self.assertEqual(refreshed.status_code, 200)
        self.assertIn("access", refreshed.data)

    def test_login_rejects_invalid_password(self):
        voter, _ = self.register_voter()
        email = Voter.objects.get(pk=voter["id"]).user.email

        response = APIClient().post(
            "/auth/token",
            {"email": email, "password": "incorrect password"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_staff_user_can_login_with_email_and_manage_candidates(self):
        client = APIClient()
        token_response = client.post(
            "/auth/token",
            {
                "email": self.admin.email,
                "password": "Secure-test-Password-93!",
            },
            format="json",
        )
        self.assertEqual(token_response.status_code, 200)
        client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}"
        )

        response = client.post(
            "/candidates",
            {
                "name": "Admin-created Candidate",
                "email": self.email("admin-candidate"),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_rejects_duplicate_email_case_insensitively(self):
        email = self.email("shared")
        first = self.post_voter(email=email)
        duplicate = self.post_candidate(email=email.upper())

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("email", duplicate.data)
        self.assertEqual(
            PersonIdentity.objects.filter(email__iexact=email).count(),
            1,
        )

    def test_rejects_duplicate_candidate_email(self):
        email = self.email("duplicate-candidate")
        first = self.post_candidate(email=email)
        duplicate = self.post_candidate(email=email.upper())

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            Candidate.objects.filter(identity__email__iexact=email).count(),
            1,
        )

    def test_database_enforces_case_insensitive_email_uniqueness(self):
        email = self.email("database-unique")
        create_voter(name="Voter", email=email)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PersonIdentity.objects.create(
                    name="Candidate",
                    email=email.upper(),
                    role="candidate",
                )

    def test_rejects_invalid_email(self):
        response = self.post_voter(email="not-an-email")

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_casts_vote_and_updates_voter_and_candidate(self):
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data

        response = self.post_vote(access_token, candidate["id"])

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["voter_id"], voter["id"])
        self.assertEqual(
            Vote.objects.filter(voter_id=voter["id"]).count(),
            1,
        )
        self.assertTrue(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 1)

    def test_voter_cannot_override_the_voter_id_in_a_vote(self):
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data

        response = self.post_vote(
            access_token,
            candidate["id"],
            voter_id=voter["id"] + 100,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("voter_id", response.data)
        self.assertFalse(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertFalse(Vote.objects.filter(voter_id=voter["id"]).exists())

    def test_lists_and_retrieves_voters_candidates_and_votes(self):
        voters = [self.register_voter() for _ in range(2)]
        candidates = [self.post_candidate().data for _ in range(2)]
        votes = [
            self.post_vote(voters[index][1], candidates[index]["id"]).data
            for index in range(2)
        ]

        voter_page = self.client.get("/voters?page_size=1")
        candidate_page = self.client.get("/candidates?page_size=1")
        vote_page = self.client.get("/votes?page_size=1")
        voter_detail = self.client.get(f"/voters/{voters[0][0]['id']}")
        candidate_detail = self.client.get(f"/candidates/{candidates[0]['id']}")
        voter_list_item = self.find_listed_item(
            "/voters",
            voters[0][0]["id"],
        )
        candidate_list_item = self.find_listed_item(
            "/candidates",
            candidates[0]["id"],
        )
        vote_list_item = self.find_listed_item("/votes", votes[0]["id"])

        for response in (voter_page, candidate_page, vote_page):
            self.assertEqual(response.status_code, 200)
            self.assertIn("count", response.data)
            self.assertIn("next", response.data)
            self.assertIn("previous", response.data)
            self.assertEqual(len(response.data["results"]), 1)
        self.assertGreaterEqual(voter_page.data["count"], 2)
        self.assertGreaterEqual(candidate_page.data["count"], 2)
        self.assertGreaterEqual(vote_page.data["count"], 2)
        self.assertTrue(
            Vote.objects.filter(
                pk=votes[0]["id"],
                voter_id=voters[0][0]["id"],
            ).exists()
        )
        self.assertIsNotNone(voter_list_item)
        self.assertEqual(voter_list_item["id"], voters[0][0]["id"])
        self.assertIsNotNone(candidate_list_item)
        self.assertEqual(candidate_list_item["id"], candidates[0]["id"])
        self.assertIsNotNone(vote_list_item)
        self.assertEqual(vote_list_item["voter_id"], voters[0][0]["id"])
        self.assertEqual(voter_detail.status_code, 200)
        self.assertEqual(voter_detail.data["id"], voters[0][0]["id"])
        self.assertEqual(candidate_detail.status_code, 200)
        self.assertEqual(candidate_detail.data["id"], candidates[0]["id"])

    def test_list_endpoints_enforce_roles_and_public_reads_remain_open(self):
        anonymous = APIClient()
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data
        voter_client = APIClient()
        voter_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        self.assertEqual(anonymous.get("/candidates").status_code, 200)
        self.assertEqual(
            anonymous.get(f"/candidates/{candidate['id']}").status_code,
            200,
        )
        self.assertEqual(anonymous.get("/votes/statistics").status_code, 200)
        self.assertEqual(anonymous.get("/voters").status_code, 401)
        self.assertEqual(anonymous.get("/votes").status_code, 401)
        self.assertEqual(
            anonymous.post("/voters", {}, format="json").status_code,
            401,
        )
        self.assertEqual(
            anonymous.post(
                "/votes",
                {"candidate_id": candidate["id"]},
                format="json",
            ).status_code,
            401,
        )
        self.assertEqual(voter_client.get("/voters").status_code, 403)
        self.assertEqual(voter_client.get("/votes").status_code, 403)
        self.assertEqual(
            voter_client.post(
                "/candidates",
                {"name": "Unauthorized", "email": self.email("unauthorized")},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            voter_client.delete(f"/candidates/{candidate['id']}").status_code,
            403,
        )
        self.assertEqual(
            voter_client.delete(f"/voters/{voter['id']}").status_code,
            403,
        )
        self.assertEqual(voter_client.get("/voters/me").data["id"], voter["id"])

    def test_rejects_second_vote_without_changing_counter(self):
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data

        first = self.post_vote(access_token, candidate["id"])
        second = self.post_vote(access_token, candidate["id"])

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(
            Vote.objects.filter(voter_id=voter["id"]).count(),
            1,
        )
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 1)

    def test_returns_not_found_for_missing_candidate(self):
        voter, access_token = self.register_voter()

        response = self.post_vote(access_token, 99999999)

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertFalse(Vote.objects.filter(voter_id=voter["id"]).exists())

    def test_returns_not_found_for_missing_voter(self):
        candidate = self.post_candidate().data

        with self.assertRaises(VoterNotFound):
            cast_vote(voter_id=99999999, candidate_id=candidate["id"])

    def test_unlinked_user_cannot_vote_or_read_voter_profile(self):
        user_model = get_user_model()
        email = self.email("unlinked")
        user = user_model.objects.create_user(
            username=f"user-{uuid.uuid4().hex}",
            email=email,
            password="Secure-test-Password-93!",
        )
        token_response = APIClient().post(
            "/auth/token",
            {"email": email, "password": "Secure-test-Password-93!"},
            format="json",
        )
        client = APIClient()
        client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}"
        )

        vote_response = client.post(
            "/votes",
            {"candidate_id": 1},
            format="json",
        )
        profile_response = client.get("/voters/me")

        self.assertTrue(user.is_authenticated)
        self.assertEqual(vote_response.status_code, 403)
        self.assertEqual(profile_response.status_code, 403)

    def test_statistics_calculate_percentages_from_votes(self):
        baseline = self.vote_totals()
        first_candidate = self.post_candidate(
            email=self.email("first-candidate")
        ).data
        second_candidate = self.post_candidate(
            email=self.email("second-candidate")
        ).data
        voters = [
            self.register_voter(email=self.email(f"stats-voter-{number}"))
            for number in range(1, 4)
        ]
        self.post_vote(voters[0][1], first_candidate["id"])
        self.post_vote(voters[1][1], first_candidate["id"])
        self.post_vote(voters[2][1], second_candidate["id"])
        voter_ids = [voter[0]["id"] for voter in voters]

        response = self.client.get("/votes/statistics")
        expected_total_votes = baseline["total_votes"] + 3
        expected_total_voters = baseline["total_voters_voted"] + 3
        statistics = {
            item["candidate_id"]: item for item in response.data["candidates"]
        }

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Vote.objects.filter(voter_id__in=voter_ids).count(),
            3,
        )
        self.assertEqual(response.data["total_votes"], expected_total_votes)
        self.assertEqual(
            response.data["total_voters_voted"],
            expected_total_voters,
        )
        self.assertEqual(statistics[first_candidate["id"]]["votes"], 2)
        self.assertEqual(
            statistics[first_candidate["id"]]["percentage"],
            round(2 * 100 / expected_total_votes, 2),
        )
        self.assertEqual(statistics[second_candidate["id"]]["votes"], 1)
        self.assertEqual(
            statistics[second_candidate["id"]]["percentage"],
            round(100 / expected_total_votes, 2),
        )

    def test_statistics_include_votes_beyond_a_page_of_results(self):
        baseline = self.vote_totals()
        candidate = self.post_candidate().data
        voters = [
            self.register_voter(email=self.email(f"bulk-voter-{number}"))
            for number in range(11)
        ]
        for _, access_token in voters:
            response = self.post_vote(access_token, candidate["id"])
            self.assertEqual(response.status_code, 201)

        vote_page = self.client.get("/votes?page_size=10")
        statistics = self.client.get("/votes/statistics")
        candidate_statistics = next(
            item
            for item in statistics.data["candidates"]
            if item["candidate_id"] == candidate["id"]
        )

        self.assertEqual(vote_page.status_code, 200)
        self.assertEqual(len(vote_page.data["results"]), 10)
        self.assertEqual(vote_page.data["count"], baseline["total_votes"] + 11)
        self.assertEqual(
            statistics.data["total_votes"],
            baseline["total_votes"] + 11,
        )
        self.assertEqual(
            statistics.data["total_voters_voted"],
            baseline["total_voters_voted"] + 11,
        )
        self.assertEqual(candidate_statistics["votes"], 11)

    def test_statistics_without_votes_return_zero_percentages(self):
        baseline = self.vote_totals()
        candidate = self.post_candidate().data
        voter = self.post_voter().data
        Voter.objects.filter(pk=voter["id"]).update(has_voted=True)

        response = self.client.get("/votes/statistics")

        candidate_statistics = next(
            item
            for item in response.data["candidates"]
            if item["candidate_id"] == candidate["id"]
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_votes"], baseline["total_votes"])
        self.assertEqual(
            response.data["total_voters_voted"],
            baseline["total_voters_voted"],
        )
        self.assertEqual(
            candidate_statistics,
            {
                "candidate_id": candidate["id"],
                "name": "Test Candidate",
                "party": "",
                "votes": 0,
                "percentage": 0.0,
            },
        )
        if baseline["total_votes"] == 0:
            self.assertEqual(response.data["total_votes"], 0)
            self.assertEqual(response.data["total_voters_voted"], 0)

    def test_statistics_with_no_candidates_return_empty_results(self):
        with (
            patch("voting.views.Candidate.objects.select_related") as select_related,
            patch(
                "voting.views.Vote.objects.aggregate",
                return_value={"total_voters_voted": 0},
            ),
        ):
            select_related.return_value.annotate.return_value.order_by.return_value = []
            response = self.client.get("/votes/statistics")

        self.assertEqual(
            response.status_code,
            200,
        )
        self.assertEqual(
            response.data,
            {
                "total_votes": 0,
                "total_voters_voted": 0,
                "candidates": [],
            },
        )

    def test_statistics_count_vote_rows_not_has_voted(self):
        baseline = self.vote_totals()
        voted_voter, access_token = self.register_voter(
            email=self.email("voted")
        )
        flag_only_voter = self.post_voter(email=self.email("flag-only")).data
        candidate = self.post_candidate().data
        self.post_vote(access_token, candidate["id"])
        Voter.objects.filter(pk=voted_voter["id"]).update(has_voted=False)
        Voter.objects.filter(pk=flag_only_voter["id"]).update(has_voted=True)

        response = self.client.get("/votes/statistics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["total_votes"],
            baseline["total_votes"] + 1,
        )
        self.assertEqual(
            response.data["total_voters_voted"],
            baseline["total_voters_voted"] + 1,
        )

    def test_cannot_delete_voter_or_candidate_with_votes(self):
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data
        self.post_vote(access_token, candidate["id"])

        voter_response = self.client.delete(f"/voters/{voter['id']}")
        candidate_response = self.client.delete(
            f"/candidates/{candidate['id']}"
        )

        self.assertEqual(voter_response.status_code, 409)
        self.assertEqual(candidate_response.status_code, 409)
        self.assertTrue(Voter.objects.filter(pk=voter["id"]).exists())
        self.assertTrue(Candidate.objects.filter(pk=candidate["id"]).exists())
        self.assertTrue(Vote.objects.filter(voter_id=voter["id"]).exists())

    def test_deleting_unrelated_records_also_deletes_their_identity(self):
        voter, _ = self.register_voter()
        user = Voter.objects.get(pk=voter["id"]).user
        candidate = self.post_candidate().data

        voter_response = self.client.delete(f"/voters/{voter['id']}")
        candidate_response = self.client.delete(
            f"/candidates/{candidate['id']}"
        )

        self.assertEqual(voter_response.status_code, 204)
        self.assertEqual(candidate_response.status_code, 204)
        self.assertFalse(PersonIdentity.objects.filter(email=user.email).exists())
        self.assertFalse(
            PersonIdentity.objects.filter(
                email__iexact=candidate["email"]
            ).exists()
        )
        self.assertFalse(get_user_model().objects.filter(pk=user.pk).exists())
        self.assertFalse(Candidate.objects.filter(pk=candidate["id"]).exists())

    def test_deleting_voter_preserves_staff_and_superuser_accounts(self):
        user_model = get_user_model()

        for flag in ("is_staff", "is_superuser"):
            with self.subTest(flag=flag):
                email = self.email(f"protected-{flag}")
                user = user_model.objects.create_user(
                    username=f"{flag}-{uuid.uuid4().hex}",
                    email=email,
                    password="Secure-test-Password-93!",
                    **{flag: True},
                )
                voter = create_voter(name="Admin Voter", email=email, user=user)

                response = self.client.delete(f"/voters/{voter.pk}")

                self.assertEqual(response.status_code, 204)
                retained_user = user_model.objects.get(pk=user.pk)
                self.assertTrue(getattr(retained_user, flag))
                self.assertFalse(Voter.objects.filter(pk=voter.pk).exists())
                self.assertFalse(Voter.objects.filter(user=retained_user).exists())
                self.assertFalse(
                    PersonIdentity.objects.filter(email__iexact=email).exists()
                )

    def test_vote_unique_constraint_exists_in_database(self):
        voter = create_voter(name="Voter", email=self.email("unique-voter"))
        candidate = create_candidate(
            name="Candidate",
            email=self.email("unique-candidate"),
        )
        Vote.objects.create(voter=voter, candidate=candidate)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Vote.objects.create(voter=voter, candidate=candidate)

    def test_vote_transaction_rolls_back_all_related_updates(self):
        voter, access_token = self.register_voter()
        candidate = self.post_candidate().data
        client = APIClient()
        client.raise_request_exception = False
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        with patch(
            "voting.services.Candidate.objects.filter",
            side_effect=RuntimeError("simulated counter update failure"),
        ):
            response = client.post(
                "/votes",
                {"candidate_id": candidate["id"]},
                format="json",
            )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(Vote.objects.filter(voter_id=voter["id"]).exists())
        self.assertFalse(Voter.objects.get(pk=voter["id"]).has_voted)
        self.assertEqual(Candidate.objects.get(pk=candidate["id"]).votes, 0)
