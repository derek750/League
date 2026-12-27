from ghostline.feed import ReversalMatcher, SeriesState, merge, split_sessions


def env(seq, *types):
    return {"sequenceNumber": seq, "events": [{"type": t} for t in types]}


def test_two_sessions_when_sequence_restarts():
    feed = [env(1, "grid-started-feed"), env(2, "x"), env(3, "grid-ended-feed"), env(1, "grid-started-feed"), env(2, "x")]
    assert [s for s, _ in split_sessions(feed)] == [1, 1, 1, 2, 2]


def test_file_without_a_feed_start_is_one_session():
    assert [s for s, _ in split_sessions([env(4, "x"), env(5, "x")])] == [1, 1]


def test_merge_keeps_what_a_partial_state_leaves_out():
    base = {"teams": [{"id": "1", "kills": 2, "side": "blue"}, {"id": "2", "kills": 0}], "valid": True}
    merge(base, {"teams": [{"id": "1", "kills": 3}]})
    assert base == {"teams": [{"id": "1", "kills": 3, "side": "blue"}, {"id": "2", "kills": 0}], "valid": True}


def test_merge_adds_new_items():
    assert merge({"games": [{"id": "a"}]}, {"games": [{"id": "b"}]}) == {"games": [{"id": "a"}, {"id": "b"}]}


def event(kind, actor="t1", target="c1", id="e", **more):
    return {"id": id, "type": kind, "action": kind.split("-")[1], "actor": {"id": actor}, "target": {"id": target}, **more}


def test_undone_pick_leaves_the_draft():
    state = SeriesState({"games": [{"id": "g", "draftActions": [{"id": "d1"}, {"id": "d2"}]}]})
    undo = event("team-!picked-character", seriesStateDelta={"games": [{"id": "g", "draftActions": [{"id": "d2"}]}]})
    state.apply(undo)
    assert state.game("g")["draftActions"] == [{"id": "d1"}]


def test_rolled_back_game_is_removed():
    state = SeriesState({"games": [{"id": "g1"}, {"id": "g2"}]})
    state.apply(event("series-!started-game", target="g2"))
    assert state.game("g2") is None and state.rolled_back_games == {"g2"}


def test_full_flag_without_a_state_changes_nothing():
    state = SeriesState({"games": [{"id": "g"}]})
    state.apply(event("grid-ended-feed", includesFullState=True))
    assert state.game("g")


def test_reversal_undoes_the_latest_matching_event_only():
    m = ReversalMatcher()
    m.add(event("player-purchased-item", id="first"), "g")
    m.add(event("player-purchased-item", id="second"), "g")
    m.add(event("player-purchased-item", id="other item", target="c2"), "g")
    assert m.add(event("player-!purchased-item"), "g") == "second"
    assert m.add(event("player-!purchased-item"), "g") == "first"
    assert m.add(event("player-!purchased-item"), "g") is None
