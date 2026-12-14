"""0.33.5 : ticks and batch actions on the lists where a batch makes sense (pilot, no root, no service).
Ticked lines are what an action applies to; with none ticked, the line under the cursor."""
import asyncio, os, sys, tempfile
from types import SimpleNamespace
import vcgtest
os.environ["HOME"] = tempfile.mkdtemp(); sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button, DataTable
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self, *a, **k): pass
def app_():
    a = T(type("A", (), {})()); a.index_ready = True; return a
async def settle(p, n=0.3): await p.pause(n)
async def press(p, scr, ident):
    scr.query_one("#" + ident, Button).press(); await settle(p)
async def confirm(p, app):
    assert type(app.screen).__name__ == "ActionConfirm", app.screen
    app.screen.query_one("#yes", Button).press(); await settle(p)

async def registry():
    lifted = []
    m.moderation_rows = lambda: [("ban", "a" * 8, "au", "motif", "2026-12-12"), ("hash", "b" * 40, "", "x", "2026-12-12"), ("ban", "c" * 8, "", "y", "2026-12-11")]
    m.lift_measure = lambda action, target: lifted.append((action, target))
    for ticked, expected in ((False, [("ban", "a" * 8)]), (True, [("ban", "a" * 8), ("ban", "c" * 8)])):
        lifted.clear(); app = app_()
        async with app.run_test(size=(100, 30)) as p:
            await settle(p); app.push_screen(m.ModerationRegistry()); await settle(p)
            scr = app.screen; table = scr.query_one("#mod-table", DataTable); table.focus(); await settle(p, .1)
            if ticked:
                await p.press("space"); await p.press("down", "down", "space"); await settle(p, .1)
                assert str(table.get_cell_at(m.Coordinate(0, 0))) == "☑" and str(table.get_cell_at(m.Coordinate(1, 0))) == "☐", "marques"
            await press(p, scr, "mod-lift"); await confirm(p, app)
            assert lifted == expected, (ticked, lifted)

async def uploads():
    restored, purged = [], []
    items = [{"name": n, "size": 1, "magnet_uri": "magnet:?xt=urn:btih:" + c * 40, "_uploads": [{"event_id": c * 64}]} for n, c in (("un", "1"), ("deux", "2"), ("trois", "3"))]
    m.my_uploads = lambda trash=False: list(items)
    m.restore_upload = lambda eid: restored.append(eid)
    m.purge_trash = lambda ids: purged.extend(ids)
    app = app_()
    async with app.run_test(size=(100, 30)) as p:
        await settle(p); app.push_screen(m.MyUploadsScreen(trash=True)); await settle(p)
        scr = app.screen; table = scr.query_one("#mine-table", DataTable); table.focus(); await settle(p, .1)
        await press(p, scr, "mine-restore")
        assert restored == ["1" * 64], restored            # nothing ticked: the cursor line
        restored.clear()
        await press(p, scr, "tick-all")
        await press(p, scr, "mine-restore")
        assert restored == ["1" * 64, "2" * 64, "3" * 64], restored
        await press(p, scr, "mine-details")                # one announcement only
        assert type(app.screen).__name__ == "MyUploadsScreen"
        await press(p, scr, "mine-purge"); await confirm(p, app)
        assert purged == ["1" * 64, "2" * 64, "3" * 64], purged
        await press(p, scr, "tick-none"); purged.clear()
        await p.press("space"); await press(p, scr, "mine-purge"); await confirm(p, app)
        assert purged == ["1" * 64], purged

async def pending():
    sent = []
    records = [{"event": {"id": str(i) * 64, "kind": 2003, "tags": [["title", t]]}, "relays": ["r1", "r2"], "accepted": [], "paths": ("a", "b")} for i, t in ((1, "un"), (2, "deux"))]
    m.pending_publications = lambda: list(records)
    m.purge_sanctioned_pending = lambda: 0
    m.sanction_reason = lambda ev: ""
    m.relay_accepts = lambda ev, relay: sent.append((ev["id"][0], relay)) or True
    m.remember_upload = lambda *a: None
    m.save_pending_publication = lambda *a: None
    app = app_()
    async with app.run_test(size=(100, 30)) as p:
        await settle(p); app.push_screen(m.PendingPublicationsScreen()); await settle(p)
        scr = app.screen; scr.query_one("#pending-table", DataTable).focus(); await settle(p, .1)
        await press(p, scr, "tick-all"); await press(p, scr, "pending-send"); await settle(p, .6)
        assert sorted(sent) == [("1", "r1"), ("1", "r2"), ("2", "r1"), ("2", "r2")], sent

async def relays():
    steps, acts = [], []
    entries = [("catalogue", "wss://a"), ("catalogue", "wss://b"), ("diffusion", "wss://c")]
    proposals = [{"url": "wss://p1", "group": "catalogue", "why": "x"}, {"url": "wss://p2", "group": "catalogue", "why": "y"}]
    m.relay_overview = lambda: SimpleNamespace(discovery_on=True, discovery_known=True, entries=list(entries), proposals=list(proposals), report=[])
    m.live_relays = lambda: (0, [])
    m.change_relay_list = lambda action, group, url: steps.append((action, group, url))
    m.relay_admin = lambda payload: acts.append(payload) or "ok"
    app = app_()
    async with app.run_test(size=(100, 30)) as p:
        await settle(p); app.push_screen(m.RelaysScreen()); await settle(p, .6)
        scr = app.screen
        scr.query_one("#relays-lists", DataTable).focus(); await settle(p, .1)
        await p.press("space", "down", "space"); await settle(p, .1)
        await press(p, scr, "relays-remove"); await settle(p, .6)
        assert steps == [("remove", "catalogue", "wss://a"), ("remove", "catalogue", "wss://b")], steps
        scr.query_one("#relays-proposals", DataTable).focus(); await settle(p, .1)
        await press(p, scr, "tick-all"); await press(p, scr, "relays-accept"); await settle(p, .6)
        assert [a["url"] for a in acts] == ["wss://p1", "wss://p2"] and all(a["action"] == "accept" for a in acts), acts

async def catalogue():
    link = lambda c: "magnet:?xt=urn:btih:" + c * 40
    copied = []
    app = app_()
    app.send_clipboard = lambda text: copied.append(text) or True
    m.still_catalogued = lambda i: True
    async with app.run_test(size=(100, 30)) as p:
        await settle(p)
        app.results = [{"id": i, "name": "n%d" % i, "size": 1, "category": 2000, "info_hash": str(i) * 40, "magnet_uri": link(str(i))} for i in (1, 2, 3)]
        app.catalog_mounted = True; app.fill_table(); await settle(p)
        table = app.screen.query_one("#results", DataTable); table.focus(); await settle(p, .1)
        await p.press("space", "down", "down", "space"); await settle(p, .1)
        assert app.ticked == {1, 3}, app.ticked
        app.action_copy(); assert copied == [link("1") + "\n" + link("3")], copied
        app.ticked.clear(); app.tick_paint(); await p.press("ctrl+a"); await settle(p, .1)
        assert app.ticked == {1, 2, 3}
        app.results = app.results[:2]; app.fill_table(); assert app.ticked == {1, 2}, "les cases de lignes absentes tombent"
async def drafts():
    from pathlib import Path
    folder = Path.home() / ".config/vercinggtorix/drafts"
    paths = [m.save_form_draft({"title": t}) for t in ("un", "deux", "trois")]
    app = app_()
    async with app.run_test(size=(100, 30)) as p:
        await settle(p); app.push_screen(m.DraftScreen()); await settle(p)
        scr = app.screen; scr.query_one("#draft-table", DataTable).focus(); await settle(p, .1)
        assert len(scr.items) == 3
        await press(p, scr, "tick-all"); await press(p, scr, "draft-open")
        assert type(app.screen).__name__ == "DraftScreen" and scr.items, "Reprendre : une seule ligne"
        await press(p, scr, "draft-trash")
        assert not list(folder.glob("*.json")) and len(list((folder / "corbeille").glob("*.json"))) == 3, "tout est à la corbeille, rien d'effacé"
        await press(p, scr, "draft-switch")
        assert scr.trash and len(scr.items) == 3
        await p.press("space"); await press(p, scr, "draft-restore")
        assert len(list(folder.glob("*.json"))) == 1 and len(scr.items) == 2
        await press(p, scr, "tick-all"); await press(p, scr, "draft-purge"); await confirm(p, app)
        assert not list((folder / "corbeille").glob("*.json")) and len(list(folder.glob("*.json"))) == 1
    # a newer draft of the same name is not overwritten by a restoration
    first = m.save_form_draft({"title": "ancien"}); m.trash_drafts([str(first)])
    newer = m.save_form_draft({"title": "encore plus récent"}, existing=first)
    restored, kept = m.restore_drafts([str(folder / "corbeille" / first.name)])
    assert (restored, kept) == (0, 1) and "encore plus récent" in newer.read_text()
    # only files of the folder are accepted
    outside = Path(tempfile.mkdtemp()) / "x.json"; outside.write_text("{}")
    try: m.trash_drafts([str(outside)]); raise SystemExit("hors dossier accepté")
    except ValueError: pass

for t in (registry, uploads, pending, relays, catalogue, drafts): asyncio.run(asyncio.wait_for(t(), 120))
print("cases à cocher : registre, uploads, publications à republier, relais, catalogue, brouillons")
