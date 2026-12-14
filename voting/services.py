from django.db import IntegrityError, transaction
from django.db.models import F

from voting.models import Candidate, PersonIdentity, PersonRole, Vote, Voter


class IdentityAlreadyExists(Exception):
    pass


class CandidateNotFound(Exception):
    pass


class VoterNotFound(Exception):
    pass


class VoterAlreadyVoted(Exception):
    pass


def _constraint_name(error):
    cause = error.__cause__
    diagnostics = getattr(cause, "diag", None)
    return getattr(diagnostics, "constraint_name", None)


def _create_person_record(*, name, email, role, record_model, **record_fields):
    normalized_email = email.strip().lower()
    try:
        with transaction.atomic():
            if PersonIdentity.objects.filter(email__iexact=normalized_email).exists():
                raise IdentityAlreadyExists

            identity = PersonIdentity.objects.create(
                name=name.strip(),
                email=normalized_email,
                role=role,
            )
            return record_model.objects.create(
                identity=identity,
                **record_fields,
            )
    except IntegrityError as error:
        if (
            _constraint_name(error)
            == "person_identity_email_case_insensitive_unique"
        ):
            raise IdentityAlreadyExists from error
        raise


def create_voter(*, name, email, user=None):
    return _create_person_record(
        name=name,
        email=email,
        role=PersonRole.VOTER,
        record_model=Voter,
        user=user,
    )


def create_candidate(*, name, email, party=""):
    return _create_person_record(
        name=name,
        email=email,
        role=PersonRole.CANDIDATE,
        record_model=Candidate,
        party=party,
    )


def cast_vote(*, voter_id, candidate_id):
    try:
        with transaction.atomic():
            try:
                voter = Voter.objects.select_for_update().get(pk=voter_id)
            except Voter.DoesNotExist as error:
                raise VoterNotFound from error

            if voter.has_voted:
                raise VoterAlreadyVoted

            try:
                candidate = Candidate.objects.select_for_update().get(
                    pk=candidate_id
                )
            except Candidate.DoesNotExist as error:
                raise CandidateNotFound from error

            vote = Vote.objects.create(voter=voter, candidate=candidate)
            Voter.objects.filter(pk=voter.pk).update(has_voted=True)
            Candidate.objects.filter(pk=candidate.pk).update(
                votes=F("votes") + 1
            )
            return vote
    except IntegrityError as error:
        if _constraint_name(error) == "vote_unique_voter":
            raise VoterAlreadyVoted from error
        raise


@transaction.atomic
def delete_voter(voter_id):
    voter = Voter.objects.select_for_update().select_related("identity").get(
        pk=voter_id
    )
    identity = voter.identity
    user = voter.user
    voter.delete()
    identity.delete()
    if user is not None and not user.is_staff and not user.is_superuser:
        user.delete()


@transaction.atomic
def delete_candidate(candidate_id):
    candidate = (
        Candidate.objects.select_for_update()
        .select_related("identity")
        .get(pk=candidate_id)
    )
    identity = candidate.identity
    candidate.delete()
    identity.delete()
