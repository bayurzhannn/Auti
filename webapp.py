"""NeuroStep pilot HTTP boundary. Run one worker per storage directory."""
from collections import OrderedDict
from contextlib import asynccontextmanager
import json
import os
from threading import Lock
import time
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import accounts
import app as controller
import pilot
import subscriptions
import payment_events
import routines
import registry
import events
from common import request_id
from uuid import uuid4
import editor
import maintenance
import asyncio
import guard
from html import escape
from starlette.responses import HTMLResponse, Response
from starlette.middleware.gzip import GZipMiddleware
from functools import lru_cache
from io import BytesIO
from PIL import Image
import workspace
from common import BASE_DIR, failure

STATIC = BASE_DIR / "static"
ORIGIN = os.getenv("NEUROSTEP_ORIGIN", "").rstrip("/")
COOKIE = "__Host-neurostep" if ORIGIN else ("neurostep-sandbox" if subscriptions.mode()=="paddle_sandbox" else "neurostep")
MAX_BODY = 36 * 1024**2
LOCKS = [Lock() for _ in range(64)]
screens: OrderedDict[str, tuple[float, dict]] = OrderedDict()
screen_guard = Lock()


@asynccontextmanager
async def lifespan(app):
    if ORIGIN:
        parsed = urlsplit(ORIGIN)
        if parsed.scheme != "https" or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
            raise RuntimeError("NEUROSTEP_ORIGIN must be an HTTPS origin")
    accounts.init()
    registry.migrate()
    job = asyncio.create_task(maintenance.supervise())
    try:
        yield
    finally:
        job.cancel()


def discard(state):
    for job in state.get("jobs", {}).values():
        job.cancel()
    if state.get("draft"):
        state["draft"].cancel()
    state.clear()


def screen(key, remove=False):
    # Called under a session stripe. Never discard another in-flight request.
    now = time.monotonic()
    with screen_guard:
        for other, (stamp, state) in list(screens.items()):
            if len(screens) < 64 and now-stamp < accounts.IDLE:
                break
            lock = LOCKS[int(other[:4], 16) % len(LOCKS)]
            if lock.acquire(blocking=False):
                try:
                    screens.pop(other)
                    discard(state)
                finally:
                    lock.release()
        state = screens.pop(key, (0, {}))[1]
        if remove:
            discard(state)
        else:
            screens[key] = now, state
        return state


def text(data, key, limit=128):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise accounts.Problem("Проверьте заполнение полей.")
    return value


def open_test():
    return os.getenv("OPEN_TEST") == "true"


def signed_out():
    reply = JSONResponse({"signedIn": False, "invitation": bool(ORIGIN) and not open_test(), "trial": open_test()})
    reply.delete_cookie(COOKIE, secure=bool(ORIGIN), httponly=True, samesite="strict")
    return reply


def operate(op, key, data, address):
    if op in ("register", "login"):
        accounts.throttle("source:" + accounts.digest(address), 80)
        login = accounts.login_name(text(data, "login"))
        password = text(data, "password")
        if op == "register":
            if data.get("adult") is not True:
                raise accounts.Problem("Регистрацию подтверждает взрослый.")
            token = accounts.register(login, password, text(data, "code").strip() if ORIGIN and not open_test() else None)
        else:
            puzzle = guard.challenge("login:" + accounts.digest(login), data)
            if puzzle:
                return JSONResponse(puzzle, 429)
            token = accounts.authenticate(login, password)
        if key:
            accounts.revoke(key)
            screen(key, remove=True)
        reply = JSONResponse({"signedIn": True})
        reply.set_cookie(COOKIE, token, max_age=accounts.LIFETIME, secure=bool(ORIGIN),
                         httponly=True, samesite="strict")
        return reply

    user = accounts.session(key) if key else None
    if not user:
        if key:
            screen(key, remove=True)
        if op == "view":
            return signed_out()
        raise accounts.Problem("Время входа истекло. Войдите снова.", 401)

    # Use a non-secret marker to detect account changes between browser tabs.
    marker = accounts.digest("browser:" + key)[:32]
    if op != "view" and text(data, "session") != marker:
        raise accounts.Problem("В этой вкладке другой аккаунт. Обновите страницу.", 409)
    if op == "logout":
        accounts.revoke(key)
        screen(key, remove=True)
        return signed_out()

    state = screen(key)
    child = bool(user["child"])
    prefs = guard.options(user["family"])
    if op == "playback":
        if child and state.get("screen")=="player" and data.get("revision")==state.get("revision"):
            events.emit(user["family"], state, "audio_played", state["index"]+1)
        return JSONResponse({"ok": True})
    if op == "unlock":
        accounts.verify_adult(user, text(data, "password"), pin=True)
        if state.get("screen") in ("player", "finale"):
            controller_action = "edit" if state["screen"] == "player" else "home"
            data = {"action": controller_action, "revision": state["revision"]}
        else:
            data = {}
        accounts.child_lock(key, False)
        child = False
    elif op == "action":
        if child and text(data, "action") not in ("next", "previous", "pause", "continue",
                                                   "help", "again", "voice", "tick"):
            raise accounts.Problem("Вернуться в кабинет может взрослый.", 403)
        if data.get("revision") != state.get("revision") or not state.get("revision"):
            raise accounts.Problem("Экран уже изменился. Откройте текущий шаг.", 409)
        action = text(data, "action")
        if action in ("create", "manual", "save", "play", "ref_commit", "feedback"):
            try:
                for name in ("title", "details", "name"):
                    guard.no_identity(text(data, name, 300))
            except ValueError as exc:
                raise accounts.Problem(str(exc)) from None
        guard.quota(user["family"], action)
    elif op != "view":
        if child:
            raise accounts.Problem("Вернуться в кабинет может взрослый.", 403)
        if op in ("membership","checkout","cancel-invoice","demo-payment","demo-refund","payment-status"):
            if op=="checkout":
                accounts.verify_adult(user, text(data,"password"))
            return JSONResponse(subscriptions.operate(user["family"],op,data))
        if op=="support-step":
            choice = text(data,"choice")
            pos = data.get("step")
            support = text(data,"support")
            if (choice not in state.get("choices",{}) or not isinstance(pos,int) or not 1<=pos<=8
                    or support not in ("", "alone", "hint", "together")):
                raise accounts.Problem("Проверьте шаг.")
            events.emit(user["family"],state,"support_recorded",pos,uid=choice,support=support)
            return JSONResponse({"ok":True})
        if op == "autosave":
            if state.get("screen") != "preview" or state.get("revision") != data.get("revision"):
                raise accounts.Problem("Черновик изменился.", 409)
            with workspace.bind(user["family"], state):
                editor.save(state, data)
            return JSONResponse({"ok":True})
        if op == "alerts":
            return JSONResponse({"help":editor.alert(user["family"])})
        if op in ("erase", "ticket"):
            accounts.verify_adult(user, text(data, "password"))
            if op == "ticket":
                return JSONResponse({"code": registry.ticket(user["family"])})
            if text(data, "confirm") != user["login"]:
                raise accounts.Problem("Введите точный логин, чтобы подтвердить удаление.")
            screen(key, remove=True)
            registry.erase(user["family"])
            return signed_out()
        if op == "support-check":
            return JSONResponse(registry.inspect_ticket(user["family"], text(data, "ticket")))
        if op == "privacy":
            accounts.verify_adult(user, text(data, "password"))
            guard.configure(user["family"], text(data, "pin"), data.get("local") is not False,
                            data.get("blur") is True)
            return JSONResponse({"ok": True})
        if op == "password":
            row = accounts.verify_adult(user, text(data, "password"))
            accounts.replace_password(row, text(data, "replacement"))
            screen(key, remove=True)
            return signed_out()
        if op == "feedback":
            accounts.feedback(user["family"], text(data, "topic"), text(data, "comment", 1000))
            return JSONResponse({"ok": True})
        if op in ("report", "invite"):
            if not user["organizer"]:
                raise accounts.Problem("Доступ разрешён только организатору.", 403)
            if op == "report":
                return JSONResponse(pilot.report(bool(ORIGIN)))
            if not ORIGIN:
                raise accounts.Problem("Для локальной регистрации приглашение не требуется.")
            accounts.throttle("invites:" + user["family"], 30)
            return JSONResponse({"code": accounts.invite()})
        raise accounts.Problem("Такого действия нет.", 404)

    result = {}
    if not child or state.get("screen") in ("player", "finale"):
        with workspace.bind(user["family"], state):
            import billing
            if not state.get("batch") or data.get("action") in ("create","manual","open","ref_start","duplicate"):
                state["batch"] = uuid4().hex
            billing.batch.set(state["batch"])
            before = state.copy()
            result = controller.render(data if op in ("action", "unlock") else None)
            try:
                if op in ("action","unlock"):
                    events.transition(user["family"], before, state, "unlock" if op=="unlock" else data.get("action"), data)
                if result.get("screen")=="home" and result.get("tab")=="progress":
                    result["timeline"] = events.report(user["family"], state.get("choices", {}))
            except Exception as exc:
                failure("event statistics", exc)
    playing = result.get("screen") in ("player", "finale")
    if playing and not child:
        accounts.child_lock(key, True)
    if child and not playing:
        result = {"screen": "locked"}
    if playing:
        # Keep parent notes, directory identifiers and creator settings out of the child view.
        for field in ("details", "room", "uid", "title", "notice"):
            result.pop(field, None)
    elif not child:
        result["login"] = user["login"]
        result["organizer"] = bool(user["organizer"])
        if result.get("screen")=="home" and result.get("tab")=="day":
            with accounts.database() as db:
                result["templates"]=routines.templates(db,user["family"])
                result["slotNames"]=routines.SLOTS
                result["planLimit"]=subscriptions.limit(db,user["family"])
        result["local"] = bool(prefs["local_only"])
        result["blur"] = bool(prefs["blur"])
    if prefs["pin"]:
        result["pin"] = True
    return JSONResponse({"signedIn": True, "session": marker, "view": result})


def serialized(op, key, data, address):
    lock = LOCKS[int(key[:4], 16) % len(LOCKS)] if key else Lock()
    with lock:
        return operate(op, key, data, address)


async def api(request):
    op = request.path_params["op"]
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return JSONResponse({"error": "Требуется JSON."}, 415)
    try:
        limit = MAX_BODY if op == "action" else 8192
        token = request.cookies.get(COOKIE, "")
        if op == "action" and not token:
            raise accounts.Problem("Войдите снова.", 401)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > limit:
                raise accounts.Problem("Слишком большой файл. Выберите меньший.", 413)
            raw.extend(chunk)
        data = json.loads(raw.decode("utf8"))
        if not isinstance(data, dict):
            raise accounts.Problem("Проверьте данные.")
        key = accounts.digest(token) if token else ""
        address = request.client.host
        if key and op == "action":
            await run_in_threadpool(accounts.throttle, "ip:" + accounts.digest(address), 900, 60)
        return await run_in_threadpool(serialized, op, key, data, address)
    except accounts.Problem as exc:
        return JSONResponse({"error": str(exc)}, exc.status)
    except (ClientDisconnect, UnicodeError, json.JSONDecodeError, RecursionError):
        return JSONResponse({"error": "Не удалось прочитать данные."}, 400)
    except Exception as exc:
        failure("api", exc)
        events.diagnostic("api", "server", 0, False)
        return JSONResponse({"error": "Не удалось выполнить запрос. Повторите попытку."}, 503)


@lru_cache(maxsize=4)
def cover(filename):
    # Only public artwork. Never resolve request paths under a media directory.
    name, width = filename.removesuffix(".webp").split("-")
    with Image.open(STATIC / (name+".png")) as image:
        image.thumbnail((int(width), int(width)))
        output = BytesIO()
        image.convert("RGB").save(output, "WEBP", quality=78)
        return output.getvalue()


async def artwork(request):
    filename = request.path_params["filename"]
    if filename not in {"desk-480.webp", "desk-960.webp", "room-480.webp", "room-960.webp"}:
        return Response(status_code=404)
    return Response(await run_in_threadpool(cover, filename), media_type="image/webp")


async def index(request):
    return FileResponse(STATIC / "index.html")


async def worker(request):
    # Served from the root so that it covers the whole site.
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


async def manifest(request):
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


async def legal(request):
    contact = escape(os.getenv("PRIVACY_CONTACT") or "Организатор установки через «Мой аккаунт» → «Оставить отзыв о пилоте»")
    return HTMLResponse((BASE_DIR / "legal.html").read_text("utf8").replace("{{contact}}", contact)
                        .replace("{{version}}", guard.VERSION))


def storage_ready():
    with accounts.database() as db:
        db.execute("SELECT 1 FROM families LIMIT 1").fetchone()
    return (STATIC / "index.html").is_file() and (BASE_DIR / "illustrations/quests.json").is_file()


async def health(request):
    try:
        ready = await run_in_threadpool(storage_ready)
    except Exception as exc:
        failure("readiness", exc)
        ready = False
    return JSONResponse({"ok": ready}, status_code=200 if ready else 503)


TIPTOP_PATHS = {"/payments/tiptop/"+kind: kind for kind in ("check","pay","fail","refund","recurrent")}


PADDLE_PATH = "/payments/paddle"


async def paddle_notify(request):
    if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
        return JSONResponse({"ok":False},415)
    try:
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>262144:
                return JSONResponse({"ok":False},413)
            raw.extend(chunk)
        await run_in_threadpool(subscriptions.notify_paddle,bytes(raw),request.headers.get("paddle-signature",""))
        return JSONResponse({"ok":True})
    except accounts.Problem as exc:
        return JSONResponse({"ok":False},exc.status)
    except (ClientDisconnect, KeyError, TypeError, ValueError, RecursionError):
        return JSONResponse({"ok":False},400)
    except Exception as exc:
        failure("Paddle notification",exc)
        return JSONResponse({"ok":False},503)


async def tiptop_notify(request):
    if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/x-www-form-urlencoded":
        return JSONResponse({"code":13},415)
    try:
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>65536:
                return JSONResponse({"code":13},413)
            raw.extend(chunk)
        signature=request.headers.get("content-hmac","").encode("ascii")
        code=await run_in_threadpool(payment_events.notify,TIPTOP_PATHS[request.scope["path"]],bytes(raw),signature)
        return JSONResponse({"code":code})
    except accounts.Problem as exc:
        return JSONResponse({"code":13},exc.status)
    except (ClientDisconnect, KeyError, ValueError, OverflowError):
        return JSONResponse({"code":13},400)
    except Exception as exc:
        failure("test notification",exc)
        return JSONResponse({"code":13},503)


site = Starlette(lifespan=lifespan, routes=[
    Route(PADDLE_PATH,paddle_notify,methods=["POST"]),
    *(Route(path, tiptop_notify, methods=["POST"]) for path in TIPTOP_PATHS),
    Route("/privacy", legal), Route("/terms", legal), Route("/", index), Route("/sw.js", worker), Route("/manifest.webmanifest", manifest), Route("/health", health), Route("/api/{op}", api, methods=["POST"]),
    Route("/art/{filename}", artwork),
    Mount("/app/static", GZipMiddleware(StaticFiles(directory=STATIC))),
])


class Boundary:
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await site(scope, receive, send)
        rid = uuid4().hex
        request_id.set(rid)
        headers = dict(scope["headers"])
        host = headers.get(b"host", b"").decode("latin1").lower()
        origin = headers.get(b"origin", b"").decode("latin1")
        expected = ORIGIN or "http://" + host
        local = host.split(":")[0] in ("localhost", "127.0.0.1")
        if ((ORIGIN and host != urlsplit(ORIGIN).netloc) or (not ORIGIN and not local)
                or (scope["method"] == "POST" and origin != expected and scope["path"] not in TIPTOP_PATHS and scope["path"] != PADDLE_PATH)):
            return await JSONResponse({"error": "Недопустимый адрес запроса."}, 403)(scope, receive, send)

        async def protect(message):
            if message["type"] == "http.response.start":
                if ORIGIN:
                    message["headers"].append((b"strict-transport-security", b"max-age=31536000"))
                message["headers"].extend([
                    (b"x-request-id",rid.encode()),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; style-src 'self' 'unsafe-inline'; "
                     b"img-src 'self' data: blob:; media-src 'self' data: blob:; "
                     b"frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"),
                ])
            await send(message)
        await site(scope, receive, protect)


app = Boundary()
