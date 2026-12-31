# Hypotheticals in Analyze

## Try the current version

Pause and choose **Analyze**. Ask “How much gold does Red mid get here?” to measure income from the cursor to the end of the selection. The answer shows the interval. “What about Blue mid?” reuses it. Ask “Analyze this play” for the team gold swing, largest individual gain and recorded events. Expand **How I got this** to check the evidence. Only clicking a timestamp seeks the replay.

Gold gained uses the change in total earned gold. Wallet questions use unspent gold. A lane filter such as “while in mid” counts changes when the champion was observed alive in that lane. Missing positions are reported separately. Payments can include passive and shared income. The feed cannot identify gold from individual last hits.

For a change, ask “What if Blue mid goes top?” and confirm **Create hypothetical**, or start a preview manually. The left map follows the recording. The right uses current positions or the last live sighting within five seconds. The preview labels earlier sightings and stops at deaths and respawns. If a requested player is missing, click the right map to choose an assumed live start. You can reposition them before saving. The preview waits for all requested starts before showing objective forecasts. Unassigned players hold. Both maps share a clock, and each chat edit rewinds the branch to the same frozen starting point.

- “What if Blue jungle and mid take dragon while Red top pushes the top outer?”
- “Have mid leave five seconds later.”
- “Assume the tower has 3,500 HP.”
- “Make the plan 60 seconds.”

Use **Edit orders locally** to choose a player and target without an API key. Tap anywhere on the right map for a custom destination. Orders can include both teams, multiple champions, a hold, lane, base, outer or inner turret, or major objective. Each player has one current destination. A follow-up replaces or retimes that order. Use **Undo order** to undo a turn. **Use as editable scene** transfers the generated paths to the editor so they can be saved or searched. Save the original first if you want both in the library. Chat history and reward projections last for this preview.

Common questions and direct orders run locally. For other wording the existing OpenRouter model selects a read-only lookup, proposed orders or a clarification. Only the new message, fixed instructions and schema go to the provider. Keep private details out of the message. Ghostline resolves players and follow-ups, reads the recording and calculates estimates locally. Ask “Analyze this hypothetical” inside the preview for the current plan and projected results. Ordinary replay questions still use the recording.

## Walking routes

Run `uv run ghostline art --navigation-only` to cache the Summoner’s Rift navigation grids. Analyze loads them locally when a replay opens. It uses A* to find the shortest route on the walkable grid, then shortens segments where the terrain permits. The projected route respects walls and side restrictions. Arrival time uses the distance along that route and the champion’s estimated movement speed at the fork. The preview shows the speed used. It applies base speed, recorded item bonuses and the movement speed soft caps. Attacks start in range, after both arrival and objective spawn. If the map has no usable route, Ghostline leaves the champion in place and skips the damage forecast. [Movement speed rules](https://wiki.leagueoflegends.com/en-us/Movement_speed)

The replay may leave the terrain variant unknown. After two drakes, the route avoids any elemental walls until the rift is identified. For Baron, select **Baron pit terrain** if you know the form. The default avoids walls from all possible forms. Estimates use walking speed and the available terrain data. Dashes, Hexgates, unit collision and temporary terrain created by abilities are outside the forecast. [Navigation grid format](https://docs.rs/ltk_navgrid/latest/ltk_navgrid/) · [Baron pit layouts](https://wiki.leagueoflegends.com/en-us/Baron_pit)

## Chat workflow

Replay Chat uses a LangGraph workflow in the browser. Like tactic search, it separates structured interpretation from local execution. The workflows use separate prompts and tools.

1. Match a common question or a direct order locally.
2. If needed, send the current sentence to OpenRouter for a typed lookup, a proposed edit or a clarification.
3. Answer from the current replay, display the edit for confirmation or ask for the missing detail.

Game state and replies stay local. The workflow uses the sidebar's existing context for follow-ups and loads with the first chat message. [LangGraph overview](https://docs.langchain.com/oss/javascript/langgraph/overview)

## Patch rules in this PR

- Outer towers use the match patch. On 25.9–25.24 the model uses 5,000 HP and five equal segments until 14:00. On 26.1–26.4 it uses 9,000 HP with 900, 1,350, 1,800, 2,250 and 2,700 HP segments. Decay applies at each hit. Temporary defensive stacks use estimated attacker counts. Nearby plate events at or before the freeze place the tower at the beginning of the remaining segment. The feed can omit positions and partial damage. An explicit chat HP value refines the estimate. [Riot 26.1](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/) · [Riot 26.3](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-3-notes/) · [Turret mechanics and patch history](https://wiki.leagueoflegends.com/en-us/Turret)
- Say “hit mid inner turret” to select that structure. Inner turret forecasts on 26.1–26.9 use 5,000 maximum HP, 60 armor and MR, and 120 local gold per plate. Starting HP is estimated from recorded breaks. You can specify starting HP in chat. Other patches support movement to the inner turret. [Riot Patch 26.1 notes](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/)
- On 26.1–26.9 the model estimates Herald, elemental dragon and Baron level from average champion level at spawn. It applies objective minimum levels, the growth curve and patch-specific health and defenses. Herald starts at an estimated 11,718 HP at level 9. The reward panel uses base XP where modeled. Additional effects such as Herald’s eye, champion abilities and contested combat remain outside the forecast. [Riot objective stats](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/) · [Rift Herald](https://wiki.leagueoflegends.com/en-us/Rift_Herald)
- Run `uv run ghostline art` to refresh the local Riot stats cache if attack range is missing, then restart the server. The viewer shows the stats version alongside the game version. Champion estimates read starting levels, item bags, attack damage, AP, movement speed, range and attack speed. Ordinary basic attacks supply the hit estimates. Movement uses the length of the walkable route. Turret hits assume a wave is present. Missing combat stats suppress the payout forecast. Uncovered patches still support movement. [Stats](../viewer/src/economy.ts) · [Objective rules](../viewer/src/objectiveStats.ts) · [Scene projection](../viewer/src/hypothetical.ts)

### Calculator boundaries

The forecast assumes the player has a clear route and can continue attacking upon arrival. Melee classification is estimated from the champion’s base attack range. Resistance stacks depend on attackers that have arrived. An existing defensive stack before the fork, a missing minion wave, a contested fight, a champion changing form or variable defenses like dragon modifiers can change the result. Gold counts the modeled plate and objective payouts only. XP is the base amount before sharing and modifiers. The HP timeline rounds for display and carries fractional damage between attacks.

The structural changes come from [26.1 turret rules](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/), [26.3 temporary armor](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-3-notes/) and [turret patch history](https://wiki.leagueoflegends.com/en-us/Turret). Objective availability follows [the replay’s spawn rules](../src/ghostline/api/rules.toml). The coach can try a movement plan on other patches. Add new combat profiles only after checking that patch’s stats and interactions.

## Further design

A coach watching a replay asks “What if we give Herald and stay bot for plates?” The map splits at the moment they asked. The recorded game plays on the left, their editable scenario plays on the right and the conversation stays open beside it.

## Future chat continuity

- **Ask in Watch.** Keep a collapsible chat on the right with a visible input and the current game time. A factual question gets an answer in place. A request to change a play opens Analyze directly. Capture the cursor on send, so model latency cannot move the starting point.
- **Click Analyze.** Pause at the current frame or the start of the selected range. Open the same split view with a draft ready for editing and focus the same chat. The coach can click a champion and choose a destination before typing anything. Until the first change, show the frozen starting positions on the right.
- **Continue the conversation.** Keep the chat, selected players, draft and undo history when collapsing the panel or returning to Watch. Reopening the same moment resumes the draft. Starting elsewhere creates a separate draft tied to that game and time. A blank scene opens a single editable map until a comparison is available.

## Desktop layout

```text
Analyze     15:05     ·     26.1                            Save as new scene
┌─────────────────────────┬─────────────────────────┬────────────────────────────┐
│ Recorded                │ Simulation · Stay bot   │ Chat                       │
│                         │                         │                            │
│       Replay map        │      Editable map       │ What if we give Herald     │
│                         │                         │ and stay for plates?       │
│                         │                         │                            │
│                         │                         │ Bot and support stay.      │
│                         │                         │ Red jungle and top take    │
│                         │                         │ Herald.                    │
│ Camps · Recorded feed   │ Camps · Projected feed  │                            │
├─────────────────────────┴─────────────────────────┤ [Change players] [Undo]    │
│ Play    15:05 ────────●────────────────── 16:05   │                            │
│ Gold earned   XP gained   Plates   Herald   Waves │ Ask about this scene…      │
└───────────────────────────────────────────────────┴────────────────────────────┘
```

Use equal-sized maps with the same orientation, zoom and pan. One play button, speed control, scrubber and jump-to-event action drive both maps. Keep the fork marked on the timeline. If the recording has a cut, show its length on the recorded track. If either side ends early, mark its endpoint and limit the comparison to the shared interval. On narrow screens switch between Recorded and Simulation at the same timestamp, with chat in a drawer.

## Future end-to-end coaching session

1. At 15:05 ask the trade question from Watch. Use the selected team for “we”. If unknown, ask “Which team stays bot?” with Blue and Red buttons. Show editable participants and assumptions in chat.
2. Build **Stay bot** from the start state. Blue bot and support push bot while Red jungle and top take Herald. Show initial orders for the other players and let the coach adjust departure, wave, target HP and stopping time. Use only information available at 15:05 to start the simulation. The recording on the left can continue to show what actually happened.
3. Edit the right map directly. Select one or more champions, click a destination or objective and set a departure time. Recompute the route, arrival, hits and payouts. Keep yellow Draw for annotations. Summarize the change in chat. A later instruction like “send support five seconds earlier” edits the same orders and shares Undo and Redo with the map. If the support has no departure yet, ask when or where to go.
4. Show recorded and projected earnings side by side. Expand any row to see its source, player, timestamp and assumptions. Clicking a row seeks both maps. Label missing recorded XP or plate attribution as unknown. Show the Eye as an asset.
5. Ask “Compare that with rotating both players.” Keep Stay bot as a draft and create **Rotate**. Offer a left-map selector for **Recorded** or **Stay bot** while Rotate plays on the right. Only the right map accepts edits. Switching back to Recorded restores the original comparison at the same time. Offer Save as new scene and Find similar plays.

**Reading the result.** For Recorded versus Simulation, show what happened alongside the projection. Call out differences in opponents’ responses and incomplete observations. For a controlled comparison, run Stay bot and Rotate with identical opponent orders and starting assumptions. The example below uses this second mode.

**Decision rule.** Compare the change in the selected team’s gold lead, calculated as (Blue earned − Red earned) in Stay minus the same difference in Rotate when coaching Blue. Reverse the perspective for Red. Show XP separately by champion, including possible level breakpoints. State what would reverse the result, such as losing the second plate or catching an extra wave. If the two teams meet, stop at first possible contact and ask for a coach assumption about disengaging or securing the objective. Until both branches cover the same interval, compare only through the earlier stop and label the rest unresolved.

## Worked example for a test

All inputs below are invented for an arithmetic test. Start with Herald alive, a Blue wave already at the Red bot outer turret and no defenders bot. Assume Blue's duo gets into attack range after 4 seconds. Set the first threshold 600 HP away and the next a further 1,350 HP away. Give the duo 100 effective damage per second before the first break and 50 afterward. These configurable rates include all siege damage in this fixture.

| Game time | Stay bot | Rotate |
|---|---|---|
| 15:05 | Blue walks toward bot turret. Red heads to Herald. | Same Red orders. Blue duo heads toward Herald. |
| 15:09 | Blue starts hitting. | Blue still travelling. |
| 15:15 | First plate breaks after 6 seconds. | No bot plate. |
| 15:37 | Red finishes Herald after 8 seconds walking and 24 seconds attacking. | Red finishes before Blue arrives in this example. |
| 15:42 | Second plate breaks after another 27 seconds. Blue stops. | No bot plate. |
| 15:45 | Blue holds bot. | Blue arrives after the take. |
| 16:05 | End both projections. | End both projections. |

At 80 gold per plate, Blue gains **160 more plate gold** by staying. With two eligible equal recipients, credit 80 each across the two breaks. Herald rewards cancel in the comparison because Red secures it in both branches. Assume Red jungle gets the last hit and credit that player 100 gold in each branch. Holding all other income equal isolates this test. With a wave lost on rotation, add its actual last hits and XP difference separately. If the wave under the turret dies at 15:30 and the coach sets a retreat then, only the first plate pays. This is the first sensitivity check. [Riot’s 26.1 turret changes](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/)

## Patch feasibility

**25.9 has no simultaneous trade.** Bot outer plates paid 125g each until 14:00. Rift Herald first spawned at 15:00. A bot push during Herald could still earn turret destruction gold, but any plate income came from an earlier decision. [Riot 25.09](https://www.leagueoflegends.com/en-gb/news/game-updates/patch-25-09-notes/) · [Riot 14.1](https://www.leagueoflegends.com/en-us/news/game-updates/patch-14-1-notes/) · [Riot 26.1, previous values](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/)

**26.1 allows the trade** from 15:00 while Herald is alive and the enemy bot outer turret has plates left. Plates persist. Each starts at 120g and loses 10g at each minute mark from 11:00 through 14:00. During Herald, one plate therefore pays 80g locally and two pay 160g. Herald pays its killer 100g. These totals exclude later damage from the summoned Herald, farm, kills and turret bonuses. [Riot 26.1, Rift Herald and Outer Turrets](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/)

On 25.9 offer “Take plates before 14:00, then rotate” or “Push bot for tower gold during Herald”. Preserve the match patch. A switch to 26.1 creates an explicitly hypothetical setup. On 26.1 Riot lists Herald at 240 XP with a 2,000-unit radius. Verify sharing, modifiers and eligibility before assigning XP to individual players. An unverified share displays as unknown. [Riot 26.1, Rift Herald](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/)

## How the agent runs

Use one language model to translate a coach’s words into a small set of orders. A local Python workflow resolves references, selects tools, runs both teams on the same clock and writes the answer from the event ledger. Start with the current OpenRouter integration and a replaceable model setting. A preset and editable fields should run the identical simulation offline.

| Coach asks | Agent action | Local execution |
|---|---|---|
| “Find games where we gave Herald for plates” | Search recorded plays | Use the existing story search for supported facts. Add a plate-window check before claiming a matching trade. |
| “Could bot get there before Herald dies?” | Estimate arrival and finish | Resolve actors and target, calculate both times, return their margin and assumptions. |
| “Simulate trading Herald for bot plates” | Build and compare branches | Generate orders, validate, simulate, preview two scenes and a ledger. |
| “Why only one plate?” | Explain an event | Read the local event trace and show the next threshold, time available and reason hitting stopped. |
| “Find plays like this route” | Search by scene | Pass the chosen draft to the existing scene finder locally. |

### Model boundary

Use a proposed `SimulationIntent` schema with closed choices for mode, side, role, target, action, stopping condition, comparison and requested metrics. Include a clarification result. Reject extra fields and unsupported actions. Example output for “From here, Blue duo takes bot plates while Red jungle and top take Herald. Compare rotating the duo for one minute.”

```json
{
  "mode": "compare",
  "start": "cursor",
  "duration_s": 60,
  "orders": [
    {"actors": ["blue.bot", "blue.support"], "action": "siege", "target": "red.bot.outer", "until": "wave_lost"},
    {"actors": ["red.jungle", "red.top"], "action": "take", "target": "herald", "until": "secured"}
  ],
  "alternative": {"actors": ["blue.bot", "blue.support"], "action": "move", "target": "herald", "until": "arrival"},
  "metrics": ["arrival", "damage", "gold", "xp"]
}
```

Bind the game, selected side, scene revision and clock on the server. Expand each order into travel, wait and interaction steps. A generic “trade” can propose this template with editable participants. Ask only when ambiguity affects the outcome. If a role is missing, a participant has conflicting orders or a target is down, return the smallest actionable correction. Never invent an unseen jungler’s location.

Keep the remote request limited to the coach's sentence and fixed instructions/schema. Resolve “here”, “they”, “five seconds earlier” and similar references against the selected branch locally. Never append replay state, drawings, prior results, tool outputs or generated scene history to a provider request. Render explanations from local event templates. Keep traces and derived scenarios local under ignored `artifacts/`. [Project data rules](../AGENT.md) · [Current request builder](../src/ghostline/ask.py) · [Story parser](../src/ghostline/story_ask.py)

### Shared chat and preview API

- `POST /api/analyze/interpret` accepts the sentence and returns the typed intent or a clarification. For a revision, return a narrow edit such as an offset to a role’s departure. No saved state changes.
- `POST /api/analyze/preview` accepts the intent or edited orders, local start reference, branch revision and overrides. Return `ready`, `needs_input` or `infeasible` plus the relevant scenes, ledger, assumptions or questions. Discard stale responses in the viewer. Keep the snapshot, rule version and input revision together so a rerun is reproducible.
- Run edits through preview for the changed simulation. Recompute both simulated branches when shared assumptions change. Read the recorded pane from the replay player. Recompute the entire short interval initially since one player's timing can change another player's rewards. Save only on an explicit coach action. Use [scene storage](../src/ghostline/api/scenes.py) for playback with a linked local simulation record for reproducibility.

### Tool choices

| Component | Role and timing |
|---|---|
| Python functions + FastAPI | First release. Use the existing strict schema request and validate locally again. Exercise each calculator directly with made-up cases. Only route to an endpoint that supports the requested schema. [Ghostline API](../src/ghostline/api/app.py) · [OpenRouter structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs) |
| MCP | Expose the same typed functions when a second local client needs discovery and invocation. Map schemas to `tools/list` and `tools/call`, return structured results. Keep game-aware tools inside an authorized local host. A local transport alone leaves the host in control of where it forwards results. [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) |
| LangChain | Optional adapter if a local model needs to choose among registered MCP tools. Use the same contracts and restrict it to allowed, read-only previews. [LangChain MCP integration](https://docs.langchain.com/oss/python/langchain/mcp) |
| LangGraph | Introduce when a coach needs to pause a multi-step run, answer questions and resume across sessions. Checkpoint locally by scenario and revision. Keep computations deterministic on resume. [Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents) · [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) |

For the first release, a simple function sequence handles the fixed dependencies. Expose **create a hypothetical**, **estimate arrival**, **compare**, **explain event** and **search** at the agent boundary. Keep individual attacks, plate thresholds and XP shares inside the simulator. This avoids a model call per tick and ensures manual edits and chat give identical results.

## Local tools to build

| Proposed function | Work and output |
|---|---|
| `snapshot_at` | Build a frozen state using only events available by the cursor. Carry player IDs, position and age, alive status, levels, items, stats, target HP, plate thresholds, waves, buffs and cooldowns where known. Tag observed, rule-based, estimated and coach-entered values. |
| `validate_plan` | Resolve sides, lanes, active objectives, participants and the exact rule coverage. Return ready, needs input or infeasible. Offer a bounded range for uncertain HP or speed, and require placement when a missing position determines the route. |
| `route_players` | Use the Rift navigation grid for lanes, jungle, river and pit entrances. Convert map points to game units, sum segment travel times with speed changes, stop in attack range and wait for spawn or wave when needed. Return timed waypoints. Flag unsupported routes, dashes and unavailable movement modifiers. |
| `simulate_branch` | Run all orders concurrently on a single game clock. Advance to arrivals, attack impacts, wave deaths, rule changes, plate breaks, objective death, contact and end time. Apply same-time events in a fixed tested order. Split uncertain last-hit outcomes into explicit alternatives. |
| `settle_rewards` | Turn each event into a unique entry with game time, event ID, target, recipient, earned gold, XP, source and uncertainty. Track damage, remaining HP and ownership separately. Sum by player then team. |
| `build_scene` | Emit a new draft with timestamped player paths and a companion event track for HP, income, assumptions and sources. Use elapsed seconds for keyframes and game seconds for rules. Respect the 90-second scene limit. |
| `compare_branches` | Use identical starting state and horizon. Report the difference in gold lead, XP by role, lost farm, time spent, objective possession, unresolved events and the assumption that flips the conclusion. |

### Calculations that determine whether the trade works

- **Turret.** Start at current HP and remaining thresholds. Use attack speed, attack damage or applicable AP scaling, minion hits, wave protection, time-dependent defenses and temporary Bulwark stacks. Recompute after each break. Credit local gold only to eligible recipients once per threshold. Show partial damage even when a plate survives. Track turret destruction and first-turret bonuses separately.
- **Herald.** Use spawn and alive state, level-scaled HP and defenses, each attacker’s arrival, attacks, assumed eye hits and available Smite. Stop on death, reset, retreat or contest. Credit the killer and XP recipients by patch. Keep a future summon as an optional later branch with a chosen lane and time.
- **Waves.** Use the same wave schedule in both branches. Model entry into range, individual minion deaths, last hits, shared XP and role modifiers. A missed wave appears as the difference between branches. Never deduct the same farm twice.
- **Uncertainty.** Provide editable low/base/high assumptions for attack rates and timing. If a result changes sign, show the break-even time or damage needed. Unknown starting XP permits a range for level-ups. Missing reward rules produce a partial subtotal with named omissions. Do not declare a winner from partial totals.

## Remaining delivery plan

1. **Lock the scenario and rules.** Add fictional 26.1 and 25.9 fixtures. Verify patch mapping, source each reward and XP formula, audit available cursor fields and add an explicit missing-input result. Gate unsupported patches. [Timer rules](../src/ghostline/api/rules.toml) · [Patch fallback](../src/ghostline/api/rules.py) · [State limitations](simulator.md)
2. **Build the calculator first.** Add a pure Python simulation module. Run the fixture as typed orders through movement, concurrent damage, waves and rewards. Start with explicit effective damage rates, then verify stat-based estimates on the supported participants. The existing model estimates champion damage taken over five-second intervals. Turret and Herald damage need separate target rules. [Damage model](../src/ghostline/damage.py) · [Current stat estimates](../viewer/src/economy.ts) · [Map conversion](../src/ghostline/geometry.py)
3. **Ship the split view and manual editing.** In [App.tsx](../viewer/src/App.tsx), replace the copy of future replay paths on Analyze entry with a cursor snapshot for simulation. Keep [ClipView](../viewer/src/ClipView.tsx) as the recorded pane. Drive it and [SceneView](../viewer/src/SceneView.tsx) from one clock. Add a local preview endpoint returning one draft per requested simulation, event tracks, ledger and missing inputs. In Analyze reuse the patch panel, team visibility, dotted past paths, yellow Draw, camp timers and original action feed. Freeze recorded state at the fork and label subsequent projected events separately. Convert scene orientation once. Save orders, assumptions and rules version alongside a new draft so it can be edited again. [Scene schema](../src/ghostline/api/schemas.py) · [Playback paths](../viewer/src/scene.ts) · [Viewer conventions](../viewer/AGENT.md)
4. **Add the side chat.** Mount one chat alongside Watch and Analyze in the parent viewer. Route the Analyze button and simulation intents through the same scene-opening function. Capture game, cursor and revision locally before awaiting interpretation. Ignore replies for a different game or stale draft. Send the sentence once to a typed planner, run the validated orders through the same preview endpoint and expose editable assumptions. In Analyze support simulate, compare, explain and revise. Route recorded-play requests to the existing search. Preserve Watch search and the tactic classifier. If parsing fails, keep the preset and previous preview available. [Search dispatch](../src/ghostline/api/finder.py)
5. **Validate and expand.** Compare candidate models on identical synthetic prompts for side, roles, target, timing, clarification, latency and cost. Consider fine-tuning only for repeatable interpretation errors. Add similarity search from the generated scene, then Herald deployment, dragon and other trades. Introduce MCP or graph orchestration when the use cases above arise.

## Future release checks

- Asking from Watch at 15:05 and clicking Analyze at 15:05 produce the same starting snapshot even if the reply arrives later. A factual question keeps Watch open. Switching games while a request is in flight cannot open the previous game’s draft.
- Play, pause, seek and change speed on the two maps. Confirm clocks stay aligned across cuts, both feeds retain their labels and simulated routes never reveal future recorded movement. Verify the narrow layout keeps the cursor when switching panes.
- Edit a route on the right, change it again in chat and undo each edit. Confirm the left recording stays intact and reloading a saved scenario reproduces the orders. Verify that comparing two simulations requires an explicit second plan.

- The worked example yields two breaks, 1,950 turret damage, 160 Blue plate gold, 100 Red Herald kill gold in both branches and a +160 change in Blue’s gold lead with other income fixed. Test solo and shared XP against independently verified examples before displaying complete totals.
- A 25.9 simultaneous request offers a legal sequence. A dead Herald, missing turret HP, missing position or unsupported patch produces an explanation or an editable assumption. Scrubbing across a gap never supplies a future sighting.
- Moving the duo’s arrival to 15:32 triggers a contest before the projected 15:37 kill. No automatic secure. Rewinding, retrying and switching sides preserve payout totals and physical targets.
- On a fixed set of 50 invented prompts, require at least 45 correct complete interpretations and zero silent team reversals or impossible payouts. Include search versus simulate, typos, shorthand, negation and follow-ups. Verify the outbound payload using a fake provider.
- A coach can type the trade, play both outcomes, inspect an XP or gold row, revise a departure and save a separate scene. The original replay and existing tactic and scene searches pass regression checks.
