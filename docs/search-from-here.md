# Search from here

A coach pauses a replay, describes a different decision, and sees how comparable decisions played out in recorded games. The paused frame supplies the starting situation. Ghostline’s existing story search interprets the requested play and finds examples. Two synchronized replays let the coach compare what each team did and what each team gained.

## First version

1. Pause at the decision point and open **Analyze**. Search from here opens directly. Consider either team by default. The coach can name Blue or Red in the sentence to choose a specific side. Show the game clock and patch. An optional map pin identifies the area the coach cares about.
2. Type a play, such as “What if we stayed bot for plates and they took Herald?” Strip the what-if framing locally before searching, or pass the original sentence if the existing parser handles it. Show how the parser understood the actions and surface any phrases it could not search.
3. Return other recorded games with the requested play, ranked by how closely their starting situation matches the paused replay. Each card shows the decision timestamp, patch, the action that matched, and the largest relevant starting difference.
4. Open a result beside the source replay. Label the panes **Your replay** and **Matching replay**. Both use one elapsed clock, with zero at their respective decision points. Keep each pane’s game clock, patch, objective timers, and event feed visible. Selecting another result preserves the source anchor and resets the comparison to zero.

Start with objective trades and turret pressure. Use the existing story vocabulary for who did what and where. Put champion-specific mechanics, vision assumptions, and precise HP predictions in the interpretation feedback or outcome notes when the available data is insufficient.

## Inputs and results

| Field | Meaning |
| --- | --- |
| Source game and decision second | Identifies the frame to compare. Capture both when the coach submits the form. |
| Optional team | Name Blue or Red in the sentence to select that side. Otherwise compare both source teams with either candidate side by role. |
| Sentence | The alternative action, including any results the coach explicitly asks to find. |
| Optional map pin | A location in map coordinates. Use it to weight nearby roles and local structures. |
| Comparison window | Start with 10 seconds of lead-in and up to 60 seconds after the decision. These are tunable defaults. |

A separate local route such as `POST /api/search-from-here` should take those fields plus a result limit. Use a Pydantic request and response in [api/schemas.py](../src/ghostline/api/schemas.py) and generate the TypeScript types. Include the parser’s interpretation, unsearched details, and a list of matches. Each match needs the existing replay reference, a separate **decision second**, the time of the first matched action, a comparable duration, starting fit, action fit, observed coverage, and a short breakdown of the matching facts and differences.

Keep the decision second distinct from the clip start. The existing API adds lead-in padding when converting story hits into replay windows. A padded start would align the wrong decision frames. [Finder](../src/ghostline/api/finder.py)

## Retrieval and ranking

1. **Freeze the source snapshot.** Read player positions, team gold, living roles, turret state and objective availability at the paused second from the local replay and game-state index. Carry coverage for every feature. A recent observed position can be useful if its age is shown and its weight decreases with age. Use information available at or before the decision second. Resolve sides and mirror coordinates exactly once using existing map helpers. [Replay library](../src/ghostline/api/library.py) · [Game state](../src/ghostline/gamestate.py) · [Map geometry](../src/ghostline/geometry.py)
2. **Parse the requested play.** Reuse the story schema and local story search. `story_ask.read_context` adds a typed optional team color from the sentence. Use recorded outcomes as hard requirements when the sentence explicitly requests them. “Stay bot for plates” asks for plate pressure; “take two plates” asks for two recorded breaks. Keep a request for an outcome report, such as “how much gold did they get?”, out of the search requirements. [Story parser](../src/ghostline/story_ask.py) · [Story schema](../src/ghostline/story.py) · [Search design](how_story_search_works.md)
3. **Retrieve a wider pool of recorded plays.** Apply the existing story filters and get more candidates than the card list needs. Try an initial cap of 100. Exclude the source game before the cap so its own footage cannot crowd out alternatives. Keep the raw candidate start and matched steps before the API adds padding. Search the few seconds leading up to the first matched action for a useful decision anchor. Limit how far back that anchor can move and include the chosen offset in the result. [Story search](../src/ghostline/story_search.py)
4. **Re-rank by starting context.** Prioritize the roles involved in the play, their starting positions, the contested objective’s state or time to spawn, and nearby turret status. Use nearby allies and enemies, team gold lead and game time as secondary signals. Keep the starting score and story score separate in the response. For the first version, use the story’s hard requirements and a minimum action fit, then sort by starting fit with action fit and observation coverage as tie-breakers. Prefer comparable patch rules where the requested play depends on them. Flag those rule differences on the card when showing a cross-patch result. [Situation filters](../src/ghostline/situation.py) · [Patch rules](../src/ghostline/api/rules.toml)

Unknown data reduces confidence and comparable coverage. A missing role stays unknown and gets excluded from the distance calculation; require enough observed roles to surface a close match. A requested objective kill still needs a recorded event. If results are sparse, show weaker starting matches with their biggest differences. If no replay satisfies the requested actions, say so and let the coach choose what to relax.

An offline fixture can provide a typed `Story` directly to test retrieval. The live path sends only the coach’s sentence and the fixed parser instructions and schema to OpenRouter. Source positions, saved scenes, retrieval scores and comparison results stay on the computer.

## Comparison and evidence

For each pane, compute the same metrics over the shared interval from its anchor to the same elapsed endpoint. If one replay ends early, stop the comparison at that shared endpoint and show which one ended. Keep recording cuts visible. Put a coverage warning next to any result that crosses a gap affecting the metric.

- **Objectives and structures.** Use recorded takes and plate breaks, with timestamps and the players the feed attributes them to.
- **Team gold swing.** Use the change in each side’s total earned gold between the interval boundaries. Label a separate plate reward only if there is direct evidence or an explicitly labeled estimate from the patch rules. The team total can include other income in the same window.
- **Relevant response.** Report what defenders did when positions were observed. Link each fact to the replay timestamp so the coach can verify it.
- **Applicability.** Summarize the strongest similarity and the most consequential difference, such as “both bot duos started in river; the matching defense had no nearby support.” A single replay is an example. Several examples show variation in how teams responded.

Build a two-replay comparison with the existing replay map, feed, timeline and clock primitives. The current simulator split view provides a layout reference. Keep this feature independent of scenario orders, pathfinding and the chat workflow. [Replay view](../viewer/src/ClipView.tsx) · [Analyze view](../viewer/src/SceneView.tsx) · [Split layout](../viewer/src/HypotheticalView.tsx)

## Implementation order

1. **Build the local ranker with an invented fixture.** Create a source frame and three recorded candidates. One has the same play and close starting state, one has the same play from a different setup, and one starts close but misses a required action. Verify the ranking and the rejection. Check whether the existing candidate pool contains the close starting match before adding any new index.
2. **Expose the contextual API.** Reuse the story parser and searcher through the existing finder. Add source exclusion, the raw decision anchor and a structured evidence breakdown. Keep ordinary sentence search and drawing-based scene search working through their current endpoints. [Finder](../src/ghostline/api/finder.py) · [API routes](../src/ghostline/api/app.py)
3. **Add Search from here to Analyze.** Wire the query form, perspective, starting context and result cards. Capture the anchor when the query is submitted and discard a stale reply if the coach switches games or starts another search. Use the existing patch and timeline components.
4. **Add the synchronized comparison.** Load two replay clips around their recorded anchors. Display outcome summaries with timestamp jumps. Make open, scrub, back, and select-another work without losing the original decision frame or the query.
5. **Review a small set of coaching examples locally.** Start with Herald for bot plates, giving a dragon to push elsewhere, and a mid rotation into a numbers advantage. Blind-review the top five against the current text search. Mark starting similarity, whether the requested play happened, and whether each stated outcome is visible in the replay. Use the review to tune retrieval depth, coverage and ranking.

## Acceptance checks

- The same story ranks a candidate with the same starting setup ahead of a candidate that began in a different setup. A required take by the wrong side is excluded.
- A mirror case gives the same score and keeps team ownership, roles, objectives and lane correct. A source frame with missing players cannot produce a falsely strong match.
- At elapsed zero both maps are at their decision points. Scrubbing back through a cut keeps the clocks aligned and preserves the original query. Taking an action at the anchor does not credit it twice in the outcome interval.
- Plate counts and gold swings match invented fixtures. Mixed-patch results explain meaningful rule differences. Unsupported wording and no-match results provide a clear path back to the form.
- Watch search, drawing-based scene search, and their existing results still work. A mocked provider receives only the coach’s current sentence and fixed instructions.

After the first version, add side-by-side results for two requested decisions from the same frozen frame if coaches find the single comparison useful.

## Built on 31 December 2026

Analyze now opens **Search from here** directly at its paused game clock, with the search form and results in the sidebar. Replay chat, hypothetical creation and macro controls are absent from this replay flow. The source stays frozen while the coach chooses an optional area and sentence. Team choice is optional: name Blue or Red in the sentence, or search either team. Results keep the parsed story, unsearched wording and original anchor while another match is opened. Selecting another match resets elapsed time to zero. Both maps retain their real orientation and have their own patch panel, timers, feed and recording-cut timeline; playback uses one shared elapsed clock.

`POST /api/search-from-here` accepts `SearchFromHereRequest` and returns `SearchFromHereAnswer`. The generated viewer types include both. The source snapshot is validated before calling the parser. Story search excludes the source game before applying the candidate cap. The ranker checks every second from the raw story start back through the configured anchor limit, then ranks starting fit, action fit and observed feature coverage separately. Replay padding never becomes the decision second.

Starting positions use observations at or before the anchor, with a five-second maximum age, rather than interpolation that can depend on a later sighting. Sightings across a death or respawn are discarded. At least four comparable roles and half the involved roles are required. Missing features lower the score and coverage. Gold uses the game-state lead or fresh earned-gold observations for all ten players. Objective state, nearby standing turrets, game clock and patch compatibility complete the breakdown. Cross-patch cards explain known changes in first spawns and flag seasonal plate differences. `[search_from_here]` in `config.toml` holds the initial retrieval depth, anchor bound, observation age and distance scales.

Story search now supports recorded `plate` takes and counts, including events without coordinates. Pressure remains a drawing unless the coach explicitly asks for breaks. Each comparison reports recorded objective/structure events, plate counts and team earned-gold changes over the same elapsed interval. Events at the anchor belong to the starting state and are excluded from gains. Both panes stop at the same endpoint. Team income is not attributed entirely to plates.

### Verification

The final run passed 548 backend tests (49 opt-in checks skipped), 84 viewer tests and the production build.

- Invented fixtures distinguish a close starting match, a different setup with the same play, and a close setup with a required objective taken by the wrong side. They also cover side mirroring, insufficient coverage, stale/future sightings, life changes, source exclusion before the cap, raw anchors, shared endpoints, exact plate counts, unknown gold, recording cuts, patch differences, unsupported wording and provider payloads.
- On the existing 20-series library, typed objective queries found 6 Herald/plate candidates and 67 dragon/tower candidates. All five returned results for each query had their required takes confirmed against the local event index. Both pools fit within the initial cap of 100. A typed mid-grouping query also returned five ranked examples from a pool capped at 100. These checks verify retrieval and accounting; they do not establish coaching usefulness.
- A browser smoke test using invented demo games and a fixed local parser opened the form, searched, loaded two maps, advanced both game clocks by the same elapsed second and selected another result. The source clock and sentence persisted and elapsed time reset to zero.

A blind coaching comparison with ordinary text search remains pending. A later live check reproduced an OpenRouter request-budget rejection at 12,000 tokens despite positive account and key balances. Retrying the same model, sentence and schema at 6,000 tokens succeeded and returned five matches. The request path now reduces its token allowance only for an explicit oversized-request rejection, bounds those retries, recognizes current and older in-flight-budget metadata, and honors bounded Retry-After delays. A generic payment response no longer claims the account is empty. The existing movement ranker remains responsible for action similarity; no new index or learned ranker was added. A requested action can finish beyond the default 60-second comparison window: its story timestamps remain on the result, while the outcome panel reports only the visible shared interval. Plate rewards are not estimated separately, and no precise HP or vision assumptions are inferred.


### Optional team choice

The perspective selector is removed. The sentence reader returns the existing story plus an optional `side`: Blue, Red or neither. Naming a team selects the source side and filters recorded candidates to that color before the candidate cap. With no team color, the ranker compares both frozen source teams against either recorded side and keeps the better starting fit for each result. Every result carries `source_view`, so comparison labels use the source team selected for that match. The result card shows the source and matching colors.

Invented tests cover either-team retrieval, explicit Blue/Red, sentence choice overriding a legacy client perspective, filtering before the cap, and matching a Red source to a Blue recorded play. Mocked provider checks preserve the sentence-only payload and required nullable side field. Live checks read Blue, Red and unspecified Baron requests correctly, each with a recorded Baron take required.
