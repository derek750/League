import pytest

from ghostline import config, demo


@pytest.fixture(scope="session")
def demo_root(tmp_path_factory):
    """A project folder that holds only made-up games."""
    root = tmp_path_factory.mktemp("project")
    (root / "config.toml").write_text((config.ROOT / "config.toml").read_text())
    with pytest.MonkeyPatch.context() as m:
        m.setattr(config, "ROOT", root)
        demo.run(games=2)
    return root


@pytest.fixture
def demo_games(demo_root, monkeypatch):
    """Point the code at the made-up games for one test."""
    monkeypatch.setattr(config, "ROOT", demo_root)
    return demo_root
