from tests.test_platform import Client, temporary_site  # noqa: F401
import accounts
import demo
import editor
import webapp
import validation


def test_isolated_autosave_and_recovery():
    user, visitor = Client(), Client()
    home = user.register("family")
    view = user.act(home, "open", choice=home["cards"][0]["id"])
    rows = [dict(text=s["text"], id=s["id"]) for s in view["rows"]][::-1]
    user.call("autosave", revision=view["revision"], title="Дома", rows=rows)
    view = user.call("view")["view"]
    assert view["title"] == "Дома" and view["rows"][0]["text"] == rows[0]["text"]
    webapp.screens.clear()
    home = user.call("view")["view"]
    assert home["hasDraft"]
    assert not visitor.register("guest")["hasDraft"]
    assert user.act(home, "recover_draft")["title"] == "Дома"


def test_duplicate_delete_and_recover():
    user = Client()
    home = user.register("family")
    view = user.act(home, "open", choice=home["cards"][0]["id"])
    view = user.act(view, "save", title="Мой день", rows=view["rows"])
    view = user.act(view, "duplicate", title="Мой день", rows=view["rows"])
    assert "копия" in view["title"]
    home = user.act(view, "delete")
    assert len(home["trash"]) == 1
    home = user.act(home, "undelete", choice=home["trash"][0]["id"])
    assert len([c for c in home["cards"] if c["saved"]]) == 2


def test_optional_help_only_once():
    client = Client()
    client.register("family")
    owner = accounts.lookup("family")["id"]
    editor.alert(owner, True)
    assert client.call("alerts")["help"]
    assert not client.call("alerts")["help"]


def test_safety_branch_and_complete_catalog():
    client = Client()
    home = client.register("parent")
    assert len(demo.QUESTS) >= 20
    for title in demo.QUESTS:
        for step in demo.steps(title):
            validation.validate_step(step["text"])
    assert (
        client.act(client.act(home, "new"), "create", title="Подожги спичку", details="")["screen"]
        == "safety"
    )
