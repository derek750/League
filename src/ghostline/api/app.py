"""The viewer's server. It listens on this computer only, because the match data is licensed."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ghostline import demo
from ghostline.api.library import Library, UnknownGame
from ghostline.api.schemas import Clip, GameSummary
from ghostline.windows import folder

HOST = "127.0.0.1"
BUILT = Path(__file__).resolve().parents[3] / "viewer" / "dist"


class Health(BaseModel):
    demo: bool
    games: int


def create_app(library: Library) -> FastAPI:
    app = FastAPI(title="Ghostline viewer")
    # A web page elsewhere can't reach the data by pointing its own domain name at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @app.exception_handler(UnknownGame)
    def unknown_game(_: Request, error: UnknownGame) -> JSONResponse:
        return JSONResponse({"detail": f"No game called {error.args[0]}"}, 404)

    @app.get("/api/health")
    def health() -> Health:
        return Health(demo=library.n == demo.NAME, games=library.games.height)

    @app.get("/api/games")
    def games(text: str = "", limit: int = 100) -> list[GameSummary]:
        return library.summaries(text, limit)

    @app.get("/api/games/{game_id}/clip")
    def clip(game_id: str, start: int = 0, end: int | None = None, view: Literal["0", "1"] = "0") -> Clip:
        return library.clip(game_id, start, end, int(view))

    @app.api_route("/api/{rest:path}", include_in_schema=False)
    def no_such_call(rest: str) -> None:
        raise HTTPException(404, f"No such call: {rest}")

    if BUILT.exists():
        app.mount("/", StaticFiles(directory=BUILT, html=True))
    return app


def serve(n: int | str | None, port: int) -> None:
    import uvicorn

    if not (folder(n, "windows") / "windows.parquet").exists():
        step = "demo" if n == demo.NAME else "windows" if n is None else f"windows --series {n}"
        raise SystemExit(f"No games to show yet. Run `uv run ghostline {step}` first.")
    if not BUILT.exists():
        print("The viewer isn't built. Run `npm install && npm run build` in viewer/, or use `npm run dev`.")
    app = create_app(Library(n))
    print(f"Open http://{HOST}:{port}")
    uvicorn.run(app, host=HOST, port=port, log_level="warning")
