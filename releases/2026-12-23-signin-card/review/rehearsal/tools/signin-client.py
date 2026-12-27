# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
# Signs in through the sign-in page as a synthetic staging member, the way a person would, and reports what it saw.
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}
EMAIL, PASSWORD = "amina.ready@example.com", "member-design-review"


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

    def sign_in(self, start, password=PASSWORD, remember=True):
        _, _, page = self.call(start)
        form = {"csrfmiddlewaretoken": re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1),
                "email": EMAIL, "password": password}
        next_value = re.search(r'<input type="hidden" name="next" value="([^"]+)">', page)
        if next_value:
            form["next"] = next_value.group(1)
        if remember:
            form["remember"] = "on"
        return self.call("/login/", form), page


CARD = 'data-layout="card"'


def look(page):
    return f"card={CARD in page} photo={'auth-photo' in page}"


if __name__ == "__main__":
    for path in ["/login/", "/login/?next=/dashboard/projects/join/", "/login/reset/", "/login/link/", "/login/setup/"]:
        status, _, page = Browser().call(path)
        print(f"  {status} {path:40} {look(page)}")
    browser = Browser()
    (status, where, _), page = browser.sign_in("/login/")
    print("  password sign-in from /login/:", status, where)
    status, _, home = browser.call("/dashboard/")
    print("  then /dashboard/:", status, "member design" if "m-ui" in home else "other page")
    browser = Browser()
    (status, where, _), page = browser.sign_in("/login/?next=/dashboard/projects/join/")
    print("  password sign-in from an email link to Projects:", status, where, "| line shown:", "Sign in to see the project." in page)
    (status, where, page), _ = Browser().sign_in("/login/", password="not-the-password")
    print("  wrong password:", status, "| stays on the card with a message:", CARD in page and 'role="alert"' in page)
    sys.exit(0)
