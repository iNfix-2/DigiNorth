# Rehearsal only: a tiny browser for the throwaway copy behind the stand-in web server. Cookies are kept by hand
# because the copy runs with debug off, so its cookies are marked secure and normal clients refuse them over http.
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8392"
HEAD = {"Host": "diginorth.net", "X-Forwarded-Proto": "https", "Origin": "https://diginorth.net"}
jar = {}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def call(path, data=None):
    headers = dict(HEAD, Referer="https://diginorth.net" + path.split("?")[0])
    if jar:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    request = urllib.request.Request(BASE + path, data=body, headers=headers, method="POST" if body is not None else "GET")
    try:
        response = opener.open(request, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    for header in response.headers.get_all("Set-Cookie") or []:
        name, value = header.split(";", 1)[0].split("=", 1)
        jar[name.strip()] = value.strip()
    return response.status if hasattr(response, "status") else response.code, response.headers.get("Location", ""), response.read().decode("utf-8", "replace")


def token(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def sign_in(email, password):
    _, _, page = call("/login/")
    status, where, _ = call("/login/", {"csrfmiddlewaretoken": token(page), "email": email, "password": password})
    return status, where


if __name__ == "__main__":
    mode = sys.argv[1]
    print("sign in:", *sign_in("amina.ready@example.com", "member-design-review"))
    result = {}
    if mode == "new":
        pages = ["/dashboard/", "/work/", "/meetings/", "/programs/", "/notifications/", "/account/", "/dashboard/projects/join/",
                 "/dashboard/community/", "/dashboard/community/members/", "/dashboard/portfolio/", "/dashboard/welcome/"]
        for path in pages:
            status, _, page = call(path)
            styles = re.findall(r'href="(/static/css/member\.[0-9a-f]+\.css)"', page)
            css = call(styles[0])[0] if styles else None
            print(f"  {status} {path:32} member shell={'m-ui' in page} member.css={css}")
        _, _, page = call("/dashboard/welcome/")
        status, where, _ = call("/dashboard/welcome/", {"csrfmiddlewaretoken": token(page), "interest": ["Product design", "Writing"],
                                                       "custom": "housing, attendance", "goal": "learn"})
        print("  saved interests on the new welcome page:", status, where)
        _, _, page = call("/dashboard/portfolio/")
        status, where, _ = call("/dashboard/portfolio/", {"csrfmiddlewaretoken": token(page), "op": "add", "source": "self",
                                                         "title": "Rehearsal: tested the attendance screen", "summary": "Made with the new page.",
                                                         "role": "Product feedback", "happened": "2026-12-23", "outcome": "", "share": "1"})
        print("  added a portfolio entry on the new page:", status, where)
    else:
        for path in ["/dashboard/", "/work/", "/meetings/", "/dashboard/portfolio/", "/dashboard/community/members/", "/account/"]:
            status, _, page = call(path)
            print(f"  {status} {path:32} member shell={'m-ui' in page} shows entry={'Rehearsal: tested the attendance screen' in html.unescape(page)}")
        print("  /dashboard/welcome/ with the old code:", call("/dashboard/welcome/")[0])
