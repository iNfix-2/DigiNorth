# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
#   new: the manager opens the dashboard, its data, the assistant, saves a finding through it, and sees the entry button.
#   old: after the undo, the dashboard is gone (404), Behaviour still works, the finding saved through the dashboard is
#        still in the register, and the old register form can add a finding with the new columns still in place.
import json
import re
import sys
import uuid
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


class Browser:
    def __init__(self):
        self.jar = {}

    def call(self, path, data=None, raw=None):
        headers = dict(HEAD, Referer="https://diginorth.net" + path.split("?")[0])
        if self.jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        body = raw if raw is not None else (urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None)
        if raw is not None:
            headers["Content-Type"] = "application/json"
            headers["X-CSRFToken"] = self.jar.get("csrftoken", "")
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
email, password = open(login).read().split()[:2]
b = Browser()
check("manager signs in", b.sign_in(email, password))
if mode == "new":
    s, _, html = b.call("/dashboard/intelligence/")
    check("dashboard page", s == 200 and 'class="bi"' in html, str(s))
    s, _, body = b.call("/dashboard/intelligence/api/data/")
    data = json.loads(body) if s == 200 else {}
    k = {m["key"]: m["value"] for m in data.get("kpis", [])}
    check("dashboard data", s == 200 and "active" in k, f"active {k.get('active')}, returning {k.get('returning')}, sessions {k.get('sessions')}")
    s, _, body = b.call("/dashboard/intelligence/api/ask/", raw=json.dumps({"q": "Who needs a reply?", "page": "follow", "mode": 0, "params": {}}).encode())
    answer = json.loads(body) if s == 200 else {}
    check("assistant answers in reports mode", s == 200 and bool(answer.get("title")), answer.get("title", body[:120]))
    s, _, body = b.call("/dashboard/intelligence/api/ask/", raw=json.dumps({"q": "Send everybody a reminder.", "page": "home", "mode": 0, "params": {}}).encode())
    said = (json.loads(body).get("title", "") + " " + json.loads(body).get("text", "")) if s == 200 else ""
    check("assistant sends nothing", s == 200 and "send" in said.lower(), said[:90] or str(s))
    s, _, body = b.call("/dashboard/intelligence/api/do/note-new/", raw=json.dumps({"title": "Rehearsal finding saved through the dashboard", "type": "observation",
                        "issue": "week1", "body": "Rehearsal only.", "token": str(uuid.uuid4())}).encode())
    check("a finding saved through the dashboard", s == 200 and json.loads(body).get("id"), body[:120])
    s, _, html = b.call("/dashboard/behaviour/")
    check("Behaviour links to the dashboard", s == 200 and 'href="/dashboard/intelligence/"' in html, str(s))
else:
    s, _, _ = b.call("/dashboard/intelligence/")
    check("dashboard is gone", s == 404, str(s))
    s, _, html = b.call("/dashboard/behaviour/?tab=register")
    check("Behaviour works on the old code", s == 200, str(s))
    check("the dashboard's finding is still in the register", "Rehearsal finding saved through the dashboard" in html)
    ref = "RR-R" + uuid.uuid4().hex[:6].upper()      # unique on every run
    s, where, html = b.post("/dashboard/behaviour/register/new/", {"reference": ref, "kind": "discovery", "title": "Added by the old code after the undo",
                            "discovered": date.today().isoformat(), "observation": "Rehearsal only.", "priority": "P2", "status": "open"})
    errors = re.findall(r'class="errorlist[^"]*"[^>]*>(.*?)</ul>', html, re.S)
    check("the old register form adds a finding with the new columns in place", s == 302,
          f"{s} {where}" + (" · " + re.sub(r"<[^>]+>", " ", " ".join(errors))[:160] if errors else ""))
