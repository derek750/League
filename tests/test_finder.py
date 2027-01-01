import pytest
import torch

from ghostline import config
from ghostline.api.finder import Finder
from ghostline.api.library import Library
from ghostline.api.scenes import to_sketch
from ghostline.api.schemas import SceneDraft
from ghostline.encoder import Encoder
from ghostline.trials import versions
from ghostline.windows import folder

SCENE = SceneDraft(seconds=20, players=[{"id": "a", "team": "us", "role": "mid", "path": [{"t": 0, "u": 0.5, "v": 0.5}, {"t": 20, "u": 0.8, "v": 0.3}]}])


@pytest.fixture
def encoder(demo_games):
    """An untrained encoder where a trained one would be. Its results mean nothing, but it runs."""
    name = config.load()["trials"]["chosen"]
    weights = folder("demo", "trials") / name / "model.pt"
    weights.parent.mkdir(parents=True, exist_ok=True)
    torch.save(Encoder(versions()[name]).state_dict(), weights)
    yield weights
    weights.unlink()


def test_the_encoder_is_mixed_in_once_it_is_trained(encoder):
    library = Library("demo")
    first = Finder(library)
    assert first.methods == ["mixed", "simple"]
    found = first.find(SCENE, "mixed", 5)
    assert len(found) == 5
    sketch = to_sketch(SCENE)
    both, simple = first.searches["mixed"].match(sketch), first.searches["simple"].match(sketch)
    assert (both.start == simple.start).all() and (both.cost == first.searches["mixed"].costs(sketch)).all()
    again = Finder(library)  # reads the vectors kept on disk
    assert again.find(SCENE, "mixed", 5) == found


def test_a_model_trained_on_every_game_also_searches_a_sample(demo_games):
    name = config.load()["trials"]["chosen"]
    weights = folder(None, "trials") / name / "model.pt"
    weights.parent.mkdir(parents=True, exist_ok=True)
    torch.save(Encoder(versions()[name]).state_dict(), weights)
    try:
        assert Finder(Library("demo")).methods == ["mixed", "simple"]
    finally:
        weights.unlink()


def test_a_mark_can_name_the_exact_search_it_judged(demo_games):
    finder, trials = Finder(Library("demo")), config.load()["trials"]
    assert finder.version("simple") == "simple"
    assert trials["chosen"] in finder.version("mixed") and str(trials["mix_weight"]) in finder.version("mixed")
    assert config.load()["ask"]["model"] in finder.version("sentence")
