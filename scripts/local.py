"""Reserve both loopback sockets before starting either service. Never stop other listeners."""

import os
import socket
import threading
from contextlib import ExitStack

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.contracts import ROOT

HOST = "127.0.0.1"


def reserve(port):
    if not 1024 <= port <= 65535:
        raise ValueError("Choose a port from 1024 to 65535")
    listener = socket.socket()
    try:
        listener.bind((HOST, port))
    except OSError:
        listener.bind((HOST, 0))
    listener.listen(128)
    return listener


def origin(sock):
    return f"http://{HOST}:{sock.getsockname()[1]}"


def frontend(api_url):
    site = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    site.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @site.get("/js/config.js")
    def config(request: Request):
        endpoint = (
            api_url.replace(HOST, "localhost")
            if request.url.hostname == "localhost"
            else api_url
        )
        return Response(
            "export const deployment={api:'" + endpoint + "',domain:'',client:''}",
            media_type="application/javascript",
        )

    @site.middleware("http")
    async def headers(req, call_next):
        response = await call_next(req)
        endpoint = (
            api_url.replace(HOST, "localhost")
            if req.url.hostname == "localhost"
            else api_url
        )
        response.headers.update(
            {
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "strict-origin-when-cross-origin",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": f"default-src 'self'; connect-src 'self' {endpoint}; img-src 'self' data: https://tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            }
        )
        return response

    @site.get("/{path}")
    def entry(path: str):
        if path in {
            "privacy",
            "content",
            "assistant",
            "features",
            "technology",
            "add-email",
            "first-login",
            "register",
            "forgot-password",
            "settings",
            "plan",
            "notifications",
            "about",
            "how-it-works",
            "favourites",
            "verify",
            "login",
            "change-password",
            "dashboard",
            "demo",
            "profile",
            "history",
            "monitoring",
            "journey",
            "reset-password",
            "family",
        }:
            return Response(
                (ROOT / "frontend/index.html").read_bytes(), media_type="text/html"
            )
        return Response(status_code=404)

    site.mount("/", StaticFiles(directory=ROOT / "frontend", html=True))
    return site


def serve(app):
    return uvicorn.Server(
        uvicorn.Config(
            app, host=HOST, log_level="warning", access_log=False, proxy_headers=False
        )
    )


def start():
    with ExitStack() as stack:
        front = stack.enter_context(reserve(int(os.getenv("FRONTEND_PORT", "5500"))))
        back = stack.enter_context(reserve(int(os.getenv("BACKEND_PORT", "8080"))))
        os.environ["FG_FRONTEND_ORIGIN"] = origin(front)
        from backend.app.main import app

        web = serve(frontend(origin(back)))
        api = serve(app)
        thread = threading.Thread(
            target=web.run, kwargs={"sockets": [front]}, daemon=True
        )
        thread.start()
        print("Frontend", origin(front), flush=True)
        print("FastAPI", origin(back) + "/docs", flush=True)
        try:
            api.run(sockets=[back])
        finally:
            web.should_exit = True
            thread.join(timeout=4)


if __name__ == "__main__":
    try:
        start()
    except KeyboardInterrupt:
        pass
