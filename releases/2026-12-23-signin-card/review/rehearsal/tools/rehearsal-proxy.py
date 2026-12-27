# Rehearsal only: a stand-in for nginx. Serves /static/ from a folder and passes everything else to gunicorn.
import http.server
import pathlib
import sys
import urllib.error
import urllib.request

PORT, BACKEND, STATIC = int(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _static(self):
        path = (STATIC / self.path.split("?")[0][len("/static/"):]).resolve()
        if STATIC.resolve() not in path.parents or not path.is_file():
            self.send_response(404); self.end_headers(); return
        body = path.read_bytes()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def _forward(self):
        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else None
        request = urllib.request.Request(BACKEND + self.path, data=data, method=self.command)
        for name, value in self.headers.items():
            if name.lower() not in ("connection", "content-length"):
                request.add_header(name, value)
        try:
            response = opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        body = response.read()
        self.send_response(response.status if hasattr(response, "status") else response.code)
        for name, value in response.headers.items():
            if name.lower() not in ("transfer-encoding", "connection", "content-length"):
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._static() if self.path.startswith("/static/") else self._forward()

    def do_POST(self):
        self._forward()


http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
