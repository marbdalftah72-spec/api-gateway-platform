# Real HTTP server front-end built on http.server (stdlib only).
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .models import Request


def make_handler(gateway):
    class GatewayHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _handle(self, method):
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k: v for k, v in self.headers.items()}
            request = Request(method=method, path=self.path, headers=headers,
                              body=body, client_ip=self.client_address[0])
            response = gateway.handle(request)
            payload = response.body or b""
            self.send_response(response.status)
            for name, value in response.headers.items():
                if name.lower() == "content-length":
                    continue
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(payload)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._handle("PUT")

        def do_PATCH(self):
            self._handle("PATCH")

        def do_DELETE(self):
            self._handle("DELETE")

        def do_HEAD(self):
            self._handle("HEAD")

        def do_OPTIONS(self):
            self._handle("OPTIONS")

        def log_message(self, fmt, *args):
            pass

    return GatewayHandler


def create_server(gateway, host="127.0.0.1", port=8080):
    return ThreadingHTTPServer((host, int(port)), make_handler(gateway))


def serve(gateway, host="127.0.0.1", port=8080):
    server = create_server(gateway, host, port)
    print("API gateway listening on http://%s:%d" % (host, int(port)))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return server
