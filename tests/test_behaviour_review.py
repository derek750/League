import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from ghostline import config
from ghostline.behaviour_review import write_page
from ghostline.windows import INTERPOLATED, MISSING, OBSERVED, Timeline


def play():
    uv = np.full((34, 10, 2), config.load()["approaches"]["pit"])
    return Timeline(uv, np.full((34, 10), OBSERVED), np.ones((34, 10), bool))


def test_page_is_local_anonymous_and_breaks_trails():
    t = play()
    t.state[4, 5] = INTERPOLATED
    t.state[5, 5] = MISSING
    t.uv[7, 5] += 0.2
    t.alive[8, 5] = False
    path = Mock(spec=Path)
    write_page(path, t, [3], [1], ["r01"])
    html = path.write_text.call_args.args[0]
    assert "https:" not in html and "http:" not in html
    [(key, frames)] = json.loads(html.split('id="clips">')[1].split("</script>")[0])
    assert key == "r01" and len(frames) == 31
    assert frames[0][0] == [0, 0, OBSERVED, 0]
    assert frames[1][0] == [0, 0, INTERPOLATED, 1]
    assert frames[1][5] == [0, 0, OBSERVED, 1]
    assert frames[2][0] is None and frames[5][0] is None
    assert all(frames[i][0][3] == 0 for i in (3, 4, 6))
    for name in ("hold", "turn", "back_off", "split", "unclear", "other"):
        assert f'value="{name}"' in html


def test_rejects_incomplete_or_ambiguous_review():
    path = Mock(spec=Path)
    with pytest.raises(ValueError, match="window"):
        write_page(path, play(), [4], [0], ["r01"])
    with pytest.raises(ValueError, match="unique"):
        write_page(path, play(), [0, 1], [0, 1], ["r01", "r01"])
    path.write_text.assert_not_called()


def test_only_scored_phases_are_requested():
    path = Mock(spec=Path)
    write_page(path, play(), [0, 1], [0, 1], ["x", "y"], np.array([[0, 0, 1], [1, 0, 1]], bool))
    html = path.write_text.call_args.args[0]
    assert "order=[2, 3, 5]" in html
