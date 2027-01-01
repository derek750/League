"""The viewer's server. It listens on this computer only, because the match data is licensed."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ghostline import art, demo
from ghostline.api.feedback import FeedbackStore, UnknownFeedback
from ghostline.api.finder import Finder, Method
from ghostline.api.library import Library, UnknownGame, empty_map
from ghostline.api.scenes import SceneStore, UnknownScene
from ghostline.api.schemas import Answer, Building, Clip, Feedback, FeedbackDraft, GameSummary, LibraryGame, Moment, Scene, SceneDraft, SceneSummary
from ghostline.ask import AskError
from ghostline.windows import folder

HOST = "127.0.0.1"
BUILT = Path(__file__).resolve().parents[3] / "viewer" / "dist"


class Health(BaseModel):
    demo: bool
    games: int
    methods: list[Method]
    sentences: bool = Field(description="Whether a play can be described in words, which needs an OpenRouter key")
    art: bool = Field(description="Whether Riot's pictures were fetched with `ghostline art`")


class SearchRequest(BaseModel):
    scene: SceneDraft
    other_games: bool = False
    every_event: bool = Field(False, description="Only find moments with all of the scene's events, instead of any of them")
    same_sides: bool = Field(False, description="Only find moments where blue does what the scene's us does and red what them does, never the other way round")
    method: Method | None = Field(None, description="Leave out for the best one available")
    k: int = Field(10, ge=1, le=50)


class AskRequest(BaseModel):
    text: str = Field(description="A play in the coach's words. It is sent to a language model through OpenRouter")
    k: int = Field(10, ge=1, le=50, description="How many of each group to send back")


def create_app(library: Library, finder: Finder, scenes: SceneStore, feedback: FeedbackStore | None = None) -> FastAPI:
    app = FastAPI(title="Ghostline viewer")
    pictures, feedback = art.folder() / "map.png", feedback or FeedbackStore()
    # A web page elsewhere can't reach the data by pointing its own domain name at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @app.exception_handler(UnknownGame)
    def unknown_game(_: Request, error: UnknownGame) -> JSONResponse:
        return JSONResponse({"detail": f"No game called {error.args[0]}"}, 404)

    @app.exception_handler(UnknownScene)
    def unknown_scene(_: Request, error: UnknownScene) -> JSONResponse:
        return JSONResponse({"detail": "That scene no longer exists"}, 404)

    @app.exception_handler(UnknownFeedback)
    def unknown_feedback(_: Request, error: UnknownFeedback) -> JSONResponse:
        return JSONResponse({"detail": "That mark no longer exists"}, 404)

    @app.get("/api/health")
    def health() -> Health:
        return Health(
            demo=library.n == demo.NAME, games=library.games.height, methods=finder.methods, sentences=finder.reads_sentences, art=pictures.exists()
        )

    @app.get("/api/catalog")
    def catalog() -> list[LibraryGame]:
        return library.catalog()

    @app.get("/api/games")
    def games(text: str = "", limit: int = 100) -> list[GameSummary]:
        return library.summaries(text, limit)

    @app.get("/api/games/{game_id}/clip")
    def clip(game_id: str, start: int = 0, end: int | None = None, view: Literal["0", "1"] = "0") -> Clip:
        return library.clip(game_id, start, end, int(view))

    @app.get("/api/map")
    def buildings() -> list[Building]:
        return empty_map()

    @app.post("/api/search")
    def search(request: SearchRequest) -> list[Moment]:
        method = request.method or finder.methods[0]
        if method not in finder.methods:
            raise HTTPException(409, "That search needs a trained encoder, and there isn't one here")
        try:
            return finder.find(request.scene, method, request.k, other_games=request.other_games, every_event=request.every_event, same_sides=request.same_sides)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/ask")
    def ask(request: AskRequest) -> Answer:
        try:
            return finder.answer(request.text, request.k)
        except AskError as error:
            raise HTTPException(error.status, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/scenes")
    def saved_scenes() -> list[SceneSummary]:
        return scenes.all()

    @app.post("/api/scenes", status_code=201)
    def create_scene(draft: SceneDraft) -> Scene:
        return scenes.create(draft)

    @app.get("/api/scenes/{scene_id}")
    def scene(scene_id: str) -> Scene:
        return scenes.get(scene_id)

    @app.put("/api/scenes/{scene_id}")
    def replace_scene(scene_id: str, draft: SceneDraft) -> Scene:
        return scenes.replace(scene_id, draft)

    @app.delete("/api/scenes/{scene_id}", status_code=204)
    def delete_scene(scene_id: str) -> None:
        scenes.delete(scene_id)

    @app.post("/api/feedback", status_code=201)
    def mark(draft: FeedbackDraft) -> Feedback:
        library.summary(draft.game_id)  # so a mark is always about a real game
        return feedback.add(draft, finder.version(draft.method))

    @app.delete("/api/feedback/{feedback_id}", status_code=204)
    def unmark(feedback_id: str) -> None:
        feedback.delete(feedback_id)

    @app.api_route("/api/{rest:path}", include_in_schema=False)
    def no_such_call(rest: str) -> None:
        raise HTTPException(404, f"No such call: {rest}")

    app.mount("/art", StaticFiles(directory=pictures.parent))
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
    library = Library(n)
    app = create_app(library, Finder(library), SceneStore())
    print(f"Open http://{HOST}:{port}")
    uvicorn.run(app, host=HOST, port=port, log_level="warning")
