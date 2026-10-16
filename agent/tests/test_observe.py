from helpers import find


def test_observation_lists_visible_interactive_elements(session):
    obs = session.observe(0)
    assert obs.title == "Fixture Shop"
    assert "Fixture Shop" in obs.headings
    names = [e.name for e in obs.elements]
    assert "Add to cart" in names and "Quantity" in names
    assert "Hidden" not in names
    assert all(e.ref.startswith("e") for e in obs.elements)


def test_select_options_and_roles_are_reported(session):
    obs = session.observe(0)
    color = next(e for e in obs.elements if e.name == "Color")
    assert color.options == ["Red", "Blue"]
    assert next(e for e in obs.elements if e.name == "About").href.endswith("/about.html")


def test_screenshot_is_saved_per_step(session, tmp_path):
    obs = session.observe(3)
    assert obs.screenshot_path == "T1/step-003.jpg"
    assert (tmp_path / "evidence" / obs.screenshot_path).stat().st_size > 0
    assert session.last_screenshot


def test_prompt_rendering_is_compact_and_mentions_refs(session):
    obs = session.observe(0)
    text = obs.to_prompt()
    assert f"[{find(obs, 'Add to cart')}]" in text and "Fixture Shop" in text
