# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
#   new: "Skip Waiting" skips the idea step and stops at review; "Skip Sending" skips it and sends the application.
#   old: after the undo, "Skip Waiting" is asked for the idea again, and the old idea step has no skip.
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}
COMMITMENT = {"motivation": "Collaborate", "hours": "4", "availability": "Flexible", "mode": "Hybrid", "processing": "on",
              "guidelines": "on", "updates": "no", "goals": "Build", "contribution": "Testing", "activities": ["Community events"],
              "beginner_support": "Guidance"}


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
            response = opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        for header in response.headers.get_all("Set-Cookie") or []:
            name, value = header.split(";", 1)[0].split("=", 1)
            self.jar[name.strip()] = value.strip()
        status = response.status if hasattr(response, "status") else response.code
        return status, response.headers.get("Location", ""), response.read().decode("utf-8", "replace")

    def post(self, path, data):
        _, _, page = self.call(path)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)
        return self.call(path, {"csrfmiddlewaretoken": token, **data})

    def sign_in(self, email):
        status, where, _ = self.post("/login/", {"email": email, "password": "ideaskip-rehearsal"})
        return status, where


def walk(email, send):
    browser = Browser()
    print("  sign in:", *browser.sign_in(email))
    status, _, page = browser.call("/join/apply/idea/")
    print(f"  idea step: {status} | skip offered: {'No idea yet?' in page}")
    status, where, _ = browser.post("/join/apply/idea/", {"skip": "later"})
    print("  skip for now:", status, where)
    status, where, _ = browser.post("/join/apply/commitment/", COMMITMENT)
    print("  availability saved:", status, where)
    status, _, page = browser.call("/join/apply/review/")
    pdf = 'name="attachment"' in page
    print(f"  review: {status} | asks for a PDF: {pdf} | says later: {'share one after you join' in page}")
    if send:
        status, where, _ = browser.post("/join/apply/review/", {})
        print("  sent:", status, where)


if __name__ == "__main__":
    if sys.argv[1] == "new":
        print("Skip Waiting"); walk("skip.waiting@example.com", send=False)
        print("Skip Sending"); walk("skip.sending@example.com", send=True)
    else:
        browser = Browser()
        print("Skip Waiting, with the old code")
        print("  sign in:", *browser.sign_in("skip.waiting@example.com"))
        print("  review step:", *browser.call("/join/apply/review/")[:2], "(the old code sends them back to the idea step)")
        status, _, page = browser.call("/join/apply/idea/")
        print(f"  idea step: {status} | skip offered: {'No idea yet?' in page}")
