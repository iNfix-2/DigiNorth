"""Small lookups the project catalogue and Home share: each project's open question, its latest change, and what a
member follows."""
from config.engage.models import Change, Follow


def project_extras(workspace):
    """({project id: open question}, {project id: latest published change}, {followed project ids})."""
    from config.dashboard.member_home import live_questions
    questions = {}
    for row in live_questions(workspace).filter(project__isnull=False):
        questions.setdefault(row.project_id, row)
    changes = {}
    for row in (Change.objects.filter(question__project__scope=workspace.scope, question__project__demo=workspace.identity.development_only,
                                      kind=Change.Kind.CHANGE).select_related("question").order_by("-created")[:60]):
        changes.setdefault(row.question.project_id, row)
    following = set(Follow.objects.filter(member=workspace).values_list("project_id", flat=True))
    return questions, changes, following
