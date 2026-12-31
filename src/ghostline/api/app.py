"""The viewer's server. It listens on this computer only, because the match data is licensed."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ghostline import art, demo
from ghostline.api.finder import Finder, Method
from ghostline.api.library import Library, UnknownGame, empty_map
from ghostline.api.scenes import SceneStore, UnknownScene
from ghostline.api.schemas import SearchFromHereAnswer, SearchFromHereRequest, Answer, Building, Clip, GameSummary, Moment, Scene, SceneDraft, SceneSummary
from ghostline import ask as planner
from ghostline.ask import AskError
from ghostline.windows import folder

HOST = "127.0.0.1"
BUILT = Path(__file__).resolve().parents[3] / "viewer" / "dist"


class Health(BaseModel):
    demo: bool
    games: int
    methods: list[Method]
    art: bool = Field(description="Whether Riot's pictures were fetched with `ghostline art`")


class SearchRequest(BaseModel):
    scene: SceneDraft
    other_games: bool = False
    method: Method | None = Field(None, description="Leave out for the best one available")
    k: int = Field(10, ge=1, le=50)


class AskRequest(BaseModel):
    text: str = Field(description="A play in the coach's words. It is sent to a language model through OpenRouter")
    k: int = Field(10, ge=1, le=50, description="How many of each group to send back")


class Instruction(BaseModel, extra="forbid"):
    side: Literal["blue", "red", "us", "them", "previous", "unspecified"]
    actors: list[str]
    target: Literal["outer", "inner", "herald", "dragon", "baron", "lane", "base", "hold", "pin", "previous"]
    lane: Literal["top", "mid", "bot"] | None
    delay: int | None
    shift: int | None
    hp: int | None


class ReplayQuery(BaseModel, extra="forbid"):
    """Select local replay tools. Resolve names, pronouns and the game clock in the viewer."""

    metrics: list[Literal["gold", "gain", "wallet", "lead", "items", "stats", "score", "level", "position", "events",
                          "timers", "objectives", "patch", "summary", "compare", "analysis", "projection", "help"]]
    subjects: list[str]
    start: int | None
    end: int | None
    relative: Literal["here", "previous", "before", "after", "scene", "game"]
    span: int | None
    lane: Literal["top", "mid", "bot"] | None


class ScenarioIntent(BaseModel, extra="forbid"):
    orders: list[Instruction]
    seconds: int | None
    question: str | None
    lookup: ReplayQuery | None


SCENARIO_PROMPT = """You are the replay assistant's tool planner. Interpret just the current message.
Choose exactly one route and fill unused fields with null or [].
1. Questions and analysis are read-only. Set lookup, no orders, no duration and no question.
Return one or more requested metrics, with subjects as typed (champion, summoner, team, color,
role, or previous for a pronoun). Keep 'Red mid' as one subject. Use [] for a general question.
Use gain for gold earned over a period or from a play, gold for total earned so far, wallet for
unspent gold. Use lead for team advantage, compare for players, events for what happened,
analysis for why or review, summary for the state, projection for an existing hypothetical result.
Times are absolute game seconds. Use start for one timestamp. For a window supply start and end.
Use relative here for now, previous for follow-ups, before/after the cursor for the last/next span
in seconds, scene for this clip, game for the whole replay. Lane only refers to where a play
occurred, not a role. Never guess names, times, or results. If a request needs unrecorded
information, ask for a clarification in question. 2. Only explicit requests to change a scene or explore a hypothetical create orders.
Set lookup to null. Asking what happened, how much was earned, or why is always read-only.
Use one order per group. Players are named by champion or top, jungle, mid, bot, support.
Bot duo means bot and support. All means all five. For sides use explicit blue/red, us for we,
them for opponents, unspecified for a champion without a side, previous for pronouns in edits.
Use an empty actors list to reuse previous actors in a follow-up. Never assume a team for an ambiguous role.
Target outer means attack the opposing outer turret (plates, push tower); lane is just move to lane.
Inner means attack the opposing inner turret (the tier-two turret). Keep explicit turret tiers.
Never substitute outer for inner. If the requested turret tier is unsupported, clarify.
Set lane on lane, inner and outer only. Other targets are move to or attack Herald, dragon or Baron,
return to own base, hold still, the coach's pin or previous for editing an order.
delay is departure seconds from the frozen moment. shift is a relative edit, earlier negative.
hp is an explicit starting objective HP override. seconds is total duration. Use null for missing numbers.
Example: send Blue mid to join top = blue mid to lane top.
Do not add other orders. If unsupported or unclear, return no orders and a short clarification
in question. Otherwise question is null. Never invent stats, results or game context."""


def create_app(library: Library, finder: Finder, scenes: SceneStore) -> FastAPI:
    app = FastAPI(title="Ghostline viewer")
    pictures = art.folder() / "map.png"
    # A web page elsewhere can't reach the data by pointing its own domain name at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @app.exception_handler(UnknownGame)
    def unknown_game(_: Request, error: UnknownGame) -> JSONResponse:
        return JSONResponse({"detail": f"No game called {error.args[0]}"}, 404)

    @app.exception_handler(UnknownScene)
    def unknown_scene(_: Request, error: UnknownScene) -> JSONResponse:
        return JSONResponse({"detail": "That scene no longer exists"}, 404)

    @app.get("/api/health")
    def health() -> Health:
        return Health(demo=library.n == demo.NAME, games=library.games.height, methods=finder.methods, art=pictures.exists())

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
            return finder.find(request.scene, method, request.k, other_games=request.other_games)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/search-from-here")
    def search_from_here(request: SearchFromHereRequest) -> SearchFromHereAnswer:
        try:
            return finder.from_here(request)
        except AskError as error:
            raise HTTPException(error.status, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/analyze/interpret")
    def interpret(request: AskRequest) -> ScenarioIntent:
        # Keep the fork, replay and previous results in the viewer.
        try:
            sentence = planner.tidy(request.text)
            order = planner.send(planner.body(sentence, SCENARIO_PROMPT, ScenarioIntent), ScenarioIntent)
        except AskError as error:
            raise HTTPException(error.status, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if order.lookup:
            q = order.lookup
            if any(t is not None and t < 0 for t in (q.start, q.end)) or (q.span is not None and q.span <= 0):
                raise HTTPException(422, "Use non-negative game times and a positive duration.")
            if order.orders or order.seconds is not None or order.question:
                raise HTTPException(422, "Ask about the recording or request a change in separate messages.")
            if not 1 <= len(q.metrics) <= 8 or len(q.subjects) > 10:
                raise HTTPException(422, "Choose up to eight questions and ten players.")
        if order.seconds is not None and not 1 <= order.seconds <= 90:
            raise HTTPException(422, "Choose a duration from 1 to 90 seconds.")
        if len(order.orders) > 10:
            raise HTTPException(422, "Give at most ten orders per message.")
        for step in order.orders:
            if (step.target in ("outer", "inner", "lane")) != (step.lane is not None):
                raise HTTPException(422, "Choose top, mid or bot for a lane order.")
            if step.delay is not None and not 0 <= step.delay <= 90:
                raise HTTPException(422, "Choose a departure within 90 seconds.")
            if step.shift is not None and (abs(step.shift) > 90 or step.delay is not None):
                raise HTTPException(422, "Use one departure or shift within 90 seconds.")
            if step.hp is not None and not 1 <= step.hp <= 50000:
                raise HTTPException(422, "Check the requested starting HP.")
        return order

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
