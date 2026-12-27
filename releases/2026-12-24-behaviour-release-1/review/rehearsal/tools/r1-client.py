# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
#   new: Amina sees the first-step card and shares it twice (one post only); a visit from a phone is recorded;
#        Daniel opens Behaviour and First replies.
#   old: after the undo, Amina's Home has no card, her post is still in Community, and a visit is still recorded.
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


class Browser:
    def __init__(self):
        self.jar = {}

    def call(self, path, data=None, raw=None, agent=None):
        headers = dict(HEAD, Referer="https://diginorth.net" + path.split("?")[0])
        if agent:
            headers["User-Agent"] = agent
        if self.jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        body = raw if raw is not None else (urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None)
        if raw is not None:
            headers["Content-Type"] = "application/json"
            headers["X-CSRFToken"] = self.jar.get("csrftoken", "")
        request = urllib.request.Request(BASE + path, data=body, headers=headers, method="POST" if body is not None else "GET")
        try:
            response = opener.open(request, timeout=30)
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

    def sign_in(self, email):
        status, where, _ = self.post("/login/", {"email": email, "password": "release1-rehearsal"})
        return status, where


def visit(browser):
    status, _, body = browser.call("/dashboard/engage/visit/", raw=json.dumps({"path": "/dashboard/", "page": "home"}).encode(), agent=PHONE)
    return status, body[:60]


def new():
    amina = Browser()
    print("  Amina signs in:", *amina.sign_in("amina.first@example.com"))
    status, _, home = amina.call("/dashboard/")
    print(f"  Home: {status} | first-step card: {'What’s one problem you’ve noticed?' in home} | audience preselected: {'value=' + chr(34) + 'community' + chr(34) + ' checked' in home}")
    answer = {"who": "First-year students who live off campus", "why": "They miss morning lectures when the bus is late", "audience": "community"}
    print("  save, shared:", *amina.post("/dashboard/first-step/", answer, form_page="/dashboard/")[:2])
    print("  save again (double tap):", *amina.post("/dashboard/first-step/", answer, form_page="/dashboard/")[:2])
    status, _, home = amina.call("/dashboard/")
    print(f"  Home after: {status} | card still offered: {'What’s one problem you’ve noticed?' in home} | menu has My program: {'<span>My program</span>' in home}")
    print("  visit from a phone:", *visit(amina))
    daniel = Browser()
    print("  Daniel signs in:", *daniel.sign_in("daniel.okafor@example.com"))
    for path, words in (("/dashboard/behaviour/", "Who we count"), ("/dashboard/behaviour/?tab=release1", "Two-minute first step saved"),
                        ("/dashboard/engagement/replies/", "A problem I&#x27;ve noticed"), ("/dashboard/behaviour/?tab=switches", "Turn off")):
        status, _, page = daniel.call(path)
        print(f"  Daniel {path}: {status} | shows '{words}': {words in page}")
    status, _, page = daniel.call("/dashboard/behaviour/?tab=switches")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)
    status, where, _ = daniel.call("/dashboard/behaviour/switch/reply_promise/", {"csrfmiddlewaretoken": token, "on": "1"})
    _, _, page = daniel.call("/dashboard/behaviour/?tab=switches")
    print(f"  reply promise turned on without cover: refused={'no agreed responder and backup' in page or 'Not turned on' in page}")


def old():
    amina = Browser()
    print("  Amina signs in:", *amina.sign_in("amina.first@example.com"))
    status, _, home = amina.call("/dashboard/")
    print(f"  Home: {status} | first-step card: {'What’s one problem you’ve noticed?' in home} | menu has Programs again: {'<span>Programs</span>' in home}")
    status, _, feed = amina.call("/dashboard/community/?show=mine")
    print(f"  Community, her posts: {status} | her shared first step is there: {'off campus' in feed}")
    print("  visit (old code, new column kept):", *visit(amina))
    daniel = Browser()
    print("  Daniel signs in:", *daniel.sign_in("daniel.okafor@example.com"))
    print("  Daniel /dashboard/behaviour/:", daniel.call("/dashboard/behaviour/")[0], "(404 expected: the old code has no such page)")
    print("  Daniel /dashboard/engagement/:", daniel.call("/dashboard/engagement/")[0])


{"new": new, "old": old}[sys.argv[1]]()
