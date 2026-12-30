import contextlib
import http.client
import io
import logging
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from scraper_check_core import SettingsError
from starlette.applications import Starlette
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from fastapi_scraper_check import ScraperCheck, current_check
from fastapi_scraper_check.__main__ import main

logging.getLogger("scraper_check_core").setLevel(logging.CRITICAL)
HOME, CLOUD = "8.20.30.40", "3.10.20.30"        # made-up visitors, in test-lists.bin
HUMAN = "/are-you-human/"
BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
    "Accept-Language": "en", "Sec-Fetch-Mode": "navigate"}
CONFIG = {"site_key": "site", "secret_key": "secret", "lists_file": str(Path(__file__).parent / "test-lists.bin"),
          "address_header": "X-Real-IP", "exempt_paths": ["/api/"]}


def pretend(check):
    check._ask_provider = lambda url, fields: {"success": fields["response"] == "good"}


def make(before=lambda app: None, after=lambda app: None, **settings):
    app = FastAPI(**settings.pop("app", {}))
    before(app)
    ScraperCheck(app, **{**CONFIG, **settings})
    after(app)
    pretend(current_check(app))
    app.mount("/files", StaticFiles(directory=Path(__file__).parent))

    @app.get("/", response_class=HTMLResponse)
    @app.post("/", response_class=HTMLResponse)
    @app.get("/item/{n}", response_class=HTMLResponse)
    async def page(n: int = 0):
        return "the page"

    @app.get("/api/thing")
    def thing():
        return {"a": "thing"}

    @app.get("/stream")
    def stream():
        return StreamingResponse(iter(["one ", "two"]))

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.send_text("hello")
        await socket.close()

    return app


def ask(app, path="/", address=HOME, method="GET", client=None, headers=None, **more):
    client = client or TestClient(app, base_url="https://shop.example")
    return client.request(method, path, headers={**BROWSER, "X-Real-IP": address, **(headers or {})}, follow_redirects=False, **more)


def passing(app, client=None, path=HUMAN, **form):
    return ask(app, path, CLOUD, "POST", client, data={"cf-turnstile-response": "good", "next": "/item/1", "why": "cloud", **form})


class FastAPITests(unittest.TestCase):
    def test_asked_passed_and_not_asked_again(self):
        app = make()
        client = TestClient(app, base_url="https://shop.example")
        self.assertEqual((ask(app).status_code, ask(app).text), (200, "the page"))
        asked = ask(app, "/item/1?a=1", CLOUD, client=client)
        self.assertEqual(asked.status_code, 403)
        self.assertIn('name="next" value="/item/1?a=1"', asked.text)
        self.assertIn("no-store", asked.headers["Cache-Control"])
        self.assertEqual(passing(app, client, **{"cf-turnstile-response": "bad"}).status_code, 403)
        passed = passing(app, client)
        self.assertEqual((passed.status_code, passed.headers["Location"]), (303, "/item/1"))
        self.assertEqual(ask(app, "/item/2", CLOUD, client=client).text, "the page")
        self.assertEqual(ask(app, HUMAN + "style.css", CLOUD).headers["Content-Type"], "text/css; charset=utf-8")
        self.assertEqual(current_check(app).watcher.totals(1).popitem()[1], {"cloud": 1, "passed": 1, "ok-cloud": 1})

    def test_what_isnt_a_page(self):
        app = make()
        for path in ("/api/thing", "/files/test_fastapi.py", "/openapi.json"):
            self.assertEqual(ask(app, path, CLOUD).status_code, 200, path)
        self.assertEqual(ask(app, "/", CLOUD, "POST").text, "the page")
        with TestClient(app).websocket_connect("/ws", headers={"X-Real-IP": CLOUD}) as socket:
            self.assertEqual(socket.receive_text(), "hello")
        self.assertEqual(ask(app, "/stream").text, "one two")
        self.assertEqual(ask(app, "/docs", CLOUD).status_code, 403)

    def test_a_folder_of_pages_is_asked(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "index.html").write_text("a page")
            app = make()
            app.mount("/guide", StaticFiles(directory=folder, html=True))
            self.assertEqual(ask(app, "/guide/").text, "a page")
            self.assertEqual(ask(app, "/guide/", CLOUD).status_code, 403)

    def test_who_is_signed_in(self):
        class Backend(AuthenticationBackend):
            async def authenticate(self, conn):
                return (AuthCredentials(), SimpleUser("me")) if "Authorization" in conn.headers else None

        def session(app):
            app.add_middleware(SessionMiddleware, secret_key="x")

        for how in ("before", "after"):
            app = make(**{how: lambda app: app.add_middleware(AuthenticationMiddleware, backend=Backend())})
            self.assertEqual(ask(app, "/", CLOUD).status_code, 403)
            self.assertEqual(ask(app, "/", CLOUD, headers={"Authorization": "me"}).status_code, 200)
            app = make(**{how: session}, signed_in=lambda request: "user_id" in request.session)

            @app.get("/api/login")
            def login(request: Request):
                request.session["user_id"] = 1

            client = TestClient(app, base_url="https://shop.example")
            self.assertEqual(ask(app, "/", CLOUD, client=client).status_code, 403)
            ask(app, "/api/login", CLOUD, client=client)
            self.assertEqual(ask(app, "/", CLOUD, client=client).status_code, 200)

        async def later(request):
            return request.url.path == "/item/7"

        self.assertEqual(ask(make(signed_in=later), "/item/7", CLOUD).status_code, 200)

    def test_with_a_content_security_policy(self):
        def policy(app):
            @app.middleware("http")
            async def add(request, call_next):
                answer = await call_next(request)
                answer.headers["Content-Security-Policy"] = "default-src 'self'"
                return answer

        for how in ("before", "after"):
            app = make(**{how: policy})
            found = ask(app, "/", CLOUD).headers["Content-Security-Policy"]
            self.assertIn("script-src 'self' https://challenges.cloudflare.com", found)
            self.assertIn("frame-src 'self' https://challenges.cloudflare.com", found)
            self.assertEqual(ask(app).headers["Content-Security-Policy"], "default-src 'self'")

    def test_compressed_and_under_a_path(self):
        app = make(after=lambda app: app.add_middleware(GZipMiddleware, minimum_size=10))
        self.assertIn("Are you human?", ask(app, "/", CLOUD).text)
        whole = FastAPI()
        whole.mount("/shop", make())
        asked = ask(whole, "/shop/item/1", CLOUD)
        self.assertIn('action="/shop/are-you-human/"', asked.text)
        self.assertIn('value="/shop/item/1"', asked.text)
        self.assertEqual(passing(whole, path="/shop/are-you-human/").status_code, 303)
        self.assertEqual(ask(whole, "/shop/files/test_fastapi.py", CLOUD).status_code, 200)
        self.assertIn('action="/sub/are-you-human/"', ask(make(app={"root_path": "/sub"}), "/item/1", CLOUD).text)

    def test_starlette_alone(self):
        app = Starlette(routes=[Route("/", lambda request: PlainTextResponse("the page"))])
        ScraperCheck(app, **CONFIG)
        self.assertEqual([ask(app).text, ask(app, "/", CLOUD).status_code], ["the page", 403])

    def test_mistakes(self):
        with self.assertRaises(SettingsError):
            make(site_keys="x")
        with self.assertRaises(RuntimeError):
            make(after=lambda app: ScraperCheck(app, **CONFIG))
        late = FastAPI()
        ask(late)
        with self.assertRaises(RuntimeError):
            ScraperCheck(late, **CONFIG)

    def test_commands(self):
        sys.modules["a_site"] = type(sys)("a_site")
        sys.modules["a_site"].app = make()

        def run(*args):
            said = io.StringIO()
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                return main(["a_site:app", *args]), said.getvalue()

        self.assertIn("yes: Rented server", run("explain", CLOUD)[1])
        self.assertEqual(run("explain", "junk")[0], 1)
        self.assertEqual(run("report")[0], 0)
        self.assertIn("Nothing", run("kept-about", HOME, "--delete")[1])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["nothing_here:app", "report"]), 2)

    def test_over_a_real_socket(self):
        server = uvicorn.Server(uvicorn.Config(make(), port=0, log_level="critical"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]

        def get(method, path, body=None, **headers):
            wire = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            wire.request(method, path, body, {**BROWSER, "X-Real-IP": CLOUD, **headers})
            answer = wire.getresponse()
            text = answer.read().decode()
            wire.close()
            return answer, text

        self.assertEqual(get("GET", "/item/1")[0].status, 403)
        passed, _ = get("POST", HUMAN, "cf-turnstile-response=good&next=/item/1", **{"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(passed.status, 303)
        self.assertEqual(get("GET", "/item/1", Cookie=passed.headers["Set-Cookie"].split(";")[0])[1], "the page")
        server.should_exit = True
        thread.join(10)
