# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
#   new: a member sets a plan and asks for a mentor; the manager sees it, takes it on, and both write in the space.
#   old: after the undo, Learn and Learning are gone (404), Home and Community still work for both.
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


class Browser:
    def __init__(self):
        self.jar = {}

    def call(self, path, data=None):
        headers = dict(HEAD, Referer="https://diginorth.net" + path.split("?")[0])
        if self.jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
        request = urllib.request.Request(BASE + path, data=body, headers=headers, method="POST" if body is not None else "GET")
        try:
            response = opener.open(request, timeout=60)
        except urllib.error.HTTPError as error:
            response = error
        for header in response.headers.get_all("Set-Cookie") or []:
            name, value = header.split(";", 1)[0].split("=", 1)
            self.jar[name.strip()] = value.strip()
        status = response.status if hasattr(response, "status") else response.code
        return status, response.headers.get("Location", ""), response.read().decode("utf-8", "replace")

    def token(self, path):
        _, _, page = self.call(path)
        found = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
        return found.group(1) if found else ""

    def post(self, path, data, form_page=None):
        return self.call(path, {"csrfmiddlewaretoken": self.token(form_page or path), **data})

    def sign_in(self, email, password):
        status, where, _ = self.post("/login/", {"email": email, "password": password})
        return status == 302 and "/login" not in where


def check(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {label}{' · ' + detail if detail else ''}")
    return ok


mode, login = sys.argv[1], sys.argv[2]
(manager_email, manager_password), (member_email, member_password) = [line.split() for line in open(login).read().strip().splitlines()[:2]]
staff, member = Browser(), Browser()
check("manager signs in", staff.sign_in(manager_email, manager_password))
check("member signs in", member.sign_in(member_email, member_password))
if mode == "new":
    s, _, html = member.call("/dashboard/")
    check("member Home has Learn in the menu and the learning card", s == 200 and 'href="/dashboard/learn/"' in html and "m-learncard" in html, str(s))
    s, _, html = member.call("/dashboard/learn/plan/")
    track = re.search(r'name="track" value="(\d+)"', html)
    check("plan page lists the live tracks", s == 200 and bool(track), str(s))
    s, where, _ = member.post("/dashboard/learn/plan/", {"track": track.group(1) if track else "", "level": "beginner", "goal": "Rehearsal goal", "hours": "5"})
    check("member saves a plan", s == 302 and where.endswith("/dashboard/learn/"), f"{s} {where}")
    s, _, html = member.call("/dashboard/learn/")
    check("Learn says steps are being prepared (none approved yet)", s == 200 and "preparing the steps" in html, str(s))
    s, where, _ = member.post("/dashboard/learn/mentor/", {"goal": "Rehearsal: please help me plan what to learn first.", "track": track.group(1) if track else "",
                                                           "help": ["Plan what to learn"], "mode": "online"})
    check("member asks for a mentor", s == 302, f"{s} {where}")
    s, _, html = staff.call("/dashboard/learning/?show=requests")
    request = re.search(r'name="request" value="(\d+)"', html)
    me = re.search(r'<option value="(\d+)">[^<]*\(me\)</option>', html)
    check("manager sees the request and can take it", s == 200 and bool(request) and bool(me), str(s))
    s, _, html = staff.call("/dashboard/learning/?show=mentors")
    askable = html.count('name="op" value="invite"')
    check("Mentors tab lists people who offered when they applied (none asked yet)", s == 200 and askable > 0, f"{askable} could be asked")
    s, where, _ = staff.post("/dashboard/learning/", {"op": "propose", "request": request.group(1) if request else "", "mentor": me.group(1) if me else "",
                                                       "show": "requests"}, form_page="/dashboard/learning/?show=requests")
    check("manager takes the request themselves", s == 302, f"{s} {where}")
    s, _, html = member.call("/dashboard/learn/")
    space = re.search(r'href="/dashboard/learn/mentorship/(\d+)/"', html)
    check("member sees their mentor", s == 200 and bool(space), str(s))
    path = f"/dashboard/learn/mentorship/{space.group(1) if space else 0}/"
    s, where, _ = member.post(path, {"op": "write", "kind": "question", "body": "Rehearsal question from the member."})
    check("member writes in the space", s == 302, f"{s} {where}")
    s, where, _ = staff.post(path, {"op": "write", "kind": "note", "body": "Rehearsal answer from the mentor."})
    check("staff mentor answers in the space", s == 302, f"{s} {where}")
    s, _, html = member.call(path)
    check("both messages are in the space", s == 200 and "Rehearsal question from the member." in html and "Rehearsal answer from the mentor." in html, str(s))
    s, _, html = staff.call("/dashboard/learning/?show=paths")
    check("Learning paths tab opens with no steps yet", s == 200 and "No steps for this track yet." in html, str(s))
    for address in ("/dashboard/community/", "/dashboard/behaviour/", "/dashboard/intelligence/"):
        s, _, _ = staff.call(address)
        check(f"manager {address}", s == 200, str(s))
else:
    for who, browser in (("member", member), ("manager", staff)):
        s, _, _ = browser.call("/dashboard/learn/")
        check(f"Learn is gone for the {who}", s == 404, str(s))
        s, _, html = browser.call("/dashboard/")
        check(f"{who} Home works on the old code, without Learn", s == 200 and 'href="/dashboard/learn/"' not in html, str(s))
        s, _, _ = browser.call("/dashboard/community/")
        check(f"{who} Community works", s == 200, str(s))
    s, _, _ = staff.call("/dashboard/learning/")
    check("Learning is gone for the manager", s == 404, str(s))
