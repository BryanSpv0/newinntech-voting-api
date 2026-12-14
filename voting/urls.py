from django.urls import path

from voting import views

urlpatterns = [
    path("voters", views.VoterListCreateView.as_view(), name="voter-list"),
    path(
        "voters/<int:pk>",
        views.VoterDetailView.as_view(),
        name="voter-detail",
    ),
    path(
        "candidates",
        views.CandidateListCreateView.as_view(),
        name="candidate-list",
    ),
    path(
        "candidates/<int:pk>",
        views.CandidateDetailView.as_view(),
        name="candidate-detail",
    ),
    path(
        "votes/statistics",
        views.VoteStatisticsView.as_view(),
        name="vote-statistics",
    ),
    path("votes", views.VoteListCreateView.as_view(), name="vote-list"),
]
