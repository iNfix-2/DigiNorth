from django.contrib.auth.decorators import login_required
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.dashboard.member_pages import about_you, hello_skip, welcome as welcome_page
from django.views.decorators.http import require_POST

from . import community, drafts, first_step, followups, insight, portfolio, projects, questions, recommend, responders, shares, teams, views

member_welcome = never_cache(login_required(require_http_methods(["GET", "POST"])(welcome_page)))

urlpatterns = [
    path("dashboard/engage/visit/", views.visit, name="engage-visit"),
    path("dashboard/engage/home-tap/", views.home_tap, name="home-tap"),
    path("dashboard/engage/visit/<int:pk>/", views.visit_time, name="engage-visit-time"),
    path("dashboard/engage/alerts/", views.alerts, name="engage-alerts"),
    path("dashboard/notice/<int:pk>/", views.open_notice, name="notice-open"),
    path("dashboard/engage/alerts-worker.js", views.alerts_worker, name="engage-alerts-worker"),
    path("dashboard/engagement/", views.engagement, name="engagement"),
    path("dashboard/engagement/switch/<slug:key>/", views.switch, name="engage-switch"),
    path("dashboard/engagement/follow-ups/", followups.board, name="return-queues"),
    path("dashboard/engagement/replies/", responders.page, name="reply-queue"),
    path("dashboard/rota/answer/", responders.answer, name="rota-answer"),
    path("dashboard/first-step/", first_step.first_step, name="first-step"),
    path("dashboard/engagement/outreach/", followups.outreach, name="return-outreach"),
    path("dashboard/engagement/participation/", insight.participation, name="participation"),
    path("dashboard/engagement/setup-reminders/", views.remind_setup, name="engage-remind-setup"),
    path("dashboard/engagement/preview/<slug:kind>/", views.preview, name="engage-preview"),
    path("dashboard/projects/join/", projects.open_projects, name="open-projects"),
    path("dashboard/projects/new/", teams.start_project, name="project-start"),
    path("dashboard/projects/<int:pk>/team/", teams.team_act, name="project-team"),
    path("dashboard/engagement/new-projects/", teams.new_projects, name="new-projects"),
    path("dashboard/projects/<int:pk>/", projects.project_page, name="project-page"),
    path("dashboard/projects/<int:pk>/invite/", projects.invite, name="project-invite"),
    path("dashboard/welcome/", member_welcome, name="member-welcome"),
    path("dashboard/hello/not-now/", never_cache(login_required(require_POST(hello_skip))), name="hello-skip"),
    path("dashboard/about-you/", never_cache(login_required(require_POST(about_you))), name="about-you"),
    path("dashboard/work/draft/<int:pk>/", drafts.editor, name="work-draft"),
    path("dashboard/work/draft/<int:pk>/preview/", drafts.preview, name="work-draft-preview"),
    path("dashboard/work/draft/<int:pk>/resolve/", drafts.resolve, name="work-draft-resolve"),
    path("dashboard/work/draft/<int:pk>/feedback/", drafts.ask, name="work-draft-ask"),
    path("dashboard/feedback/<int:pk>/", drafts.reply, name="feedback-reply"),
    path("dashboard/projects/question/<int:pk>/", questions.question, name="question"),
    path("dashboard/projects/question/<int:pk>/review/", questions.review, name="question-review"),
    path("dashboard/projects/questions/", questions.lead, name="question-lead"),
    path("dashboard/projects/questions/<int:pk>/edit/", questions.lead, name="question-edit"),
    path("dashboard/projects/<int:pk>/follow/", questions.follow_project, name="project-follow"),
    path("dashboard/portfolio/", portfolio.portfolio, name="portfolio"),
    path("dashboard/projects/suggested/", recommend.choose, name="recommend-choose"),
    path("dashboard/feedback/<int:pk>/add/", drafts.add_reply, name="feedback-add"),
    path("dashboard/community/", community.feed, name="community-feed"),
    path("dashboard/community/act/", community.act, name="community-act"),
    path("dashboard/community/post/<int:pk>/", community.post_detail, name="community-post"),
    path("dashboard/community/post/<int:pk>/picture/", community.post_image, name="community-post-image"),
    path("dashboard/community/members/", community.members, name="members"),
    path("dashboard/community/members/<int:pk>/", community.member_card, name="member-card"),
    path("dashboard/community/members/<int:pk>/photo/", community.member_photo, name="member-photo"),
    path("dashboard/community/challenges/", community.challenges, name="challenges"),
    path("dashboard/community/challenges/new/", community.challenge_form, name="challenge-new"),
    path("dashboard/community/challenges/<int:pk>/", community.challenge, name="challenge"),
    path("dashboard/community/challenges/<int:pk>/edit/", community.challenge_form, name="challenge-edit"),
    path("go/<str:token>/", views.go, name="engage-go"),
    path("j/<slug:slug>/", shares.landing, name="share-link"),
    path("dashboard/engagement/links/", shares.links, name="share-links"),
    path("dashboard/engagement/links/<int:pk>/", shares.report, name="share-link-report"),
    path("go/stop/<str:token>/", views.stop, name="engage-stop"),
]
