"""Explanations and help for the community pages, in the tables management already edits on the Guidance page.

Undoing it removes them again, and puts back the old words of the welcome-tour step about Community."""
from django.db import migrations

PAGES = [
    ("community-feed", "", "Community feed",
     "Where DigiNorth members talk: share what you're working on, ask for help and cheer each other on.",
     "Write a post, ask a question or show what you made\nReply to people and cheer their posts\nPost an update on a project you're part of\nSee who is most active this month",
     "Who's here", "/dashboard/community/members/"),
    ("community-feed", "management", "Community feed",
     "Where members talk. Reply quickly: being noticed is what brings people back.",
     "Pin an important post to the top\nHide a post or reply that breaks the rules (it stays visible to management)\nSet this week's challenge",
     "Set a challenge", "/dashboard/community/challenges/new/"),
    ("community-post", "", "A post", "One post and all its replies.", "Reply, or cheer the post\nOpen the author's card", "", ""),
    ("members", "", "Members",
     "Who's here: find people with the skills you need, or people learning the same things as you.",
     "Search by name, skill, interest, institution or project\nOpen someone's card to see their posts and badges\nLeave the directory if you'd rather not be listed",
     "Add my skills", "/people/"),
    ("member-card", "", "A member's card",
     "What this person shares with the community: skills, interests, projects, cohort, posts and badges. Never their email or phone.",
     "See their latest posts and reply\nSee their points, streak and badges", "", ""),
    ("challenges", "", "Weekly challenges",
     "A small challenge each week. Take part by sharing a post, earn points and keep your streak going.",
     "Take part in this week's challenge\nSee how points, streaks and badges work\nSee who is most active this month",
     "", ""),
    ("challenge", "", "A challenge",
     "Take part by sharing your entry. It shows here and on the feed for everyone.",
     "Write your entry and add a picture or link\nRead and reply to other people's entries", "", ""),
    ("challenge-new", "", "Set a challenge",
     "Keep it small: something a member can do in under an hour and share as a post.",
     "Give it a clear title and say exactly what to share\nChoose the days it runs and its points\nMembers get a notice on the start day", "", ""),
    ("challenge-edit", "", "Edit a challenge", "Change the words, the days or the points.", "", "", ""),
]

ARTICLES = [
    ("How do I post on the community feed?",
     "Open Community from the menu. Write in the box at the top and choose Post.\n"
     "- Choose Question if you want help, or Show and tell for something you made.\n"
     "- Add a picture or a link if it helps.\n- On a project team? Choose the project to post it as a project update.\n"
     "- You get a notice when someone replies.",
     "post share write feed community question update picture", "community-feed home", "", True, "Community feed", "/dashboard/community/"),
    ("How do points, streaks and badges work?",
     "You earn points for what you do on DigiNorth:\n"
     "- Weekly challenge: the points it shows, usually 10.\n- Handing in a task: 10, once per task.\n- Joining a project team: 5.\n"
     "- A post: 2, for up to 3 posts a week.\n- A reply: 1, for up to 5 replies a week.\n"
     "Your streak is the number of weeks in a row you did at least one of these. Badges mark firsts, such as your first post or first challenge.",
     "points streak badges leaderboard score challenge rank", "challenges challenge community-feed", "", True, "Challenges", "/dashboard/community/challenges/"),
    ("Who can see my card in the member directory?",
     "Everyone signed in to DigiNorth can see your name, photo, institution, skills, interests, projects and cohort.\n"
     "Your email, phone, location and biography are never shown.\n"
     "To leave the directory, open Members and choose Leave the directory. Your posts still show your name.",
     "directory members privacy hide card photo visible who can see", "members member-card", "", True, "Members", "/dashboard/community/members/"),
    ("How do I post an update on my project?",
     "Open Projects to join, find your project and choose Post an update, or choose the project in the box on the community feed.\n"
     "- Two or three lines: what the team did this week and what help you need.\n"
     "- Newcomers read these first, so a weekly update brings people to your team.",
     "project update progress weekly lead team post", "open-projects community-feed", "", False, "Projects to join", "/dashboard/projects/join/"),
    ("How do I run a weekly challenge?",
     "Open Challenges in Community and choose New challenge.\n"
     "- Keep it to under an hour, and say exactly what to share, such as a photo, a link or three sentences.\n"
     "- Choose the days it runs. Members get a notice on the start day, and it appears on their home page and in their weekly email.\n"
     "- Reply to the entries: being noticed is what makes people take part again.",
     "challenge create set run weekly points members", "challenges challenge-new", "management", False, "New challenge", "/dashboard/community/challenges/new/"),
]

OLD_STEP = "Community has news from DigiNorth and opportunities for you."
NEW_STEP = "Community is where members talk: share updates, ask questions, take the weekly challenge and see who's here."


def fill(apps, schema_editor):
    PageGuide = apps.get_model("guide", "PageGuide")
    HelpArticle = apps.get_model("guide", "HelpArticle")
    for key, role, title, purpose, can_do, next_label, next_url in PAGES:
        PageGuide.objects.get_or_create(key=key, role=role, defaults=dict(title=title, purpose=purpose, can_do=can_do,
                                                                          next_label=next_label, next_url=next_url))
    for order, (title, body, keywords, pages, roles, faq, label, url) in enumerate(ARTICLES, 1):
        HelpArticle.objects.get_or_create(title=title, defaults=dict(body=body, keywords=keywords, pages=pages, roles=roles, faq=faq,
                                                                     link_label=label, link_url=url, order=260 + order * 10))
    apps.get_model("guide", "TourStep").objects.filter(tour="welcome", role="member", text=OLD_STEP).update(text=NEW_STEP)


def empty(apps, schema_editor):
    apps.get_model("guide", "PageGuide").objects.filter(key__in={key for key, *_ in PAGES}).delete()
    apps.get_model("guide", "HelpArticle").objects.filter(title__in=[title for title, *_ in ARTICLES]).delete()
    apps.get_model("guide", "TourStep").objects.filter(tour="welcome", role="member", text=NEW_STEP).update(text=OLD_STEP)


class Migration(migrations.Migration):
    dependencies = [("engage", "0003_community"), ("guide", "0002_starting_guidance")]
    operations = [migrations.RunPython(fill, empty)]
