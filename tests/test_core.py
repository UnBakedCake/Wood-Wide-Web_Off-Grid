"""End-to-end tests of the services without the UI or Ollama (the AI-free path, SET-02)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


@pytest.fixture()
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("WWW_DATA_DIR", str(tmp_path / "data"))
    import importlib
    import www.config as cfg
    importlib.reload(cfg)
    for mod in list(sys.modules):
        if mod.startswith("www.") and mod != "www.config":
            del sys.modules[mod]
    from www.services import Core
    c = Core()
    c.ai.status = lambda max_age=5.0: {"running": False, "models": [], "loaded": [], "model": "x",
                                       "model_installed": False}
    c.economy.plant("Oakley", "Tester", seed=42)
    yield c
    c.close()


@pytest.fixture()
def files(tmp_path):
    from fixtures import make_docx, make_pdf, make_pptx
    return {"pptx": make_pptx(tmp_path / "Photosynthesis_lecture.pptx"),
            "pdf": make_pdf(tmp_path / "photo.pdf"),
            "docx": make_docx(tmp_path / "notes.docx"),
            "scanned": make_pdf(tmp_path / "scan.pdf", pages=[[]])}


def test_import_pptx_with_notes_and_slide_numbers(core, files):
    t = time.perf_counter()
    r = core.importer.import_file(files["pptx"], subject="Biology")
    assert time.perf_counter() - t < 5  # NFR-06
    chunks = core.repo.get_chunks(r.deck_id)
    assert chunks[1]["slide_or_page"] == "Slide 2"
    assert "by-product" in chunks[1]["notes"]  # speaker notes (IMP-04)
    deck = core.repo.get_deck(r.deck_id)
    assert deck["title"] == "Photosynthesis lecture" and deck["subject"] == "Biology"  # IMP-06


def test_reimport_updates_not_duplicates(core, files):
    a = core.importer.import_file(files["pptx"])
    b = core.importer.import_file(files["pptx"])
    assert a.deck_id == b.deck_id and b.status == "updated"  # IMP-08
    assert len(core.repo.list_decks()) == 1


def test_pdf_and_docx(core, files):
    p = core.importer.import_file(files["pdf"])
    assert core.repo.get_chunks(p.deck_id)[0]["slide_or_page"] == "Page 1"
    d = core.importer.import_file(files["docx"])
    assert any(c["slide_or_page"].startswith("Section: Chlorophyll") for c in core.repo.get_chunks(d.deck_id))


def test_scanned_pdf_message(core, files):
    from www.workers import FriendlyError
    with pytest.raises(FriendlyError, match="scanned"):  # IMP-13
        core.importer.import_file(files["scanned"])


def test_chunk_windows_limits():
    from www.services.importer import ChunkIn, split_long
    from www.services.prep import model_windows
    long = [ChunkIn("Page 1", "word " * 2500)]
    parts = split_long(long)
    assert all(len(p.text.split()) <= 1000 for p in parts)  # IMP-07
    ws = model_windows([{"slide_or_page": f"Slide {i}", "text": "w " * 300, "notes": ""} for i in range(10)])
    assert all(w["words"] <= 1000 for w in ws)


def test_fallback_summary_terms_questions(core, files):
    r = core.importer.import_file(files["pptx"])
    s = core.study.deck_summary(r.deck_id, "short")
    assert s["engine"] == "fallback" and s["text"].count("•") == 5
    assert "[Slide" in s["text"]  # SUM-08
    assert core.study.deck_summary(r.deck_id, "short")["cached"]  # SUM-05
    terms = core.study.key_terms(r.deck_id)
    assert len(terms) >= 4
    res = core.study.generate_questions(r.deck_id, 10)
    qs = core.repo.list_questions(r.deck_id)
    assert res["count"] == len(qs) >= 5
    for q in qs:
        assert len(q["options"]) == 4 and 0 <= q["correct_index"] <= 3 and q["explanation"]  # QGN-02
    stems = [q["stem"] for q in qs]
    from www.services.textkit import is_near_duplicate
    assert not any(is_near_duplicate(a, b) for i, a in enumerate(stems) for b in stems[i + 1:])  # QGN-06


def test_validation_rejects_bad_ai_output():
    from www.services.questions import validate_question
    good = {"stem": "What is 2+2?", "options": ["1", "2", "3", "4"], "correct_index": 3, "explanation": "Maths."}
    assert validate_question(good)
    assert validate_question({**good, "options": ["1", "2", "3"]}) is None
    assert validate_question({**good, "correct_index": 7}) is None
    assert validate_question({**good, "options": ["1", "1", "3", "4"]}) is None
    assert validate_question({**good, "explanation": ""}) is None
    assert validate_question({**good, "correct_index": "D"})["correct_index"] == 3


def test_ai_path_with_retries(core, files):
    """QGN-03: bad JSON is retried; valid questions are kept."""
    r = core.importer.import_file(files["pptx"])
    calls = {"n": 0}

    def fake_json(prompt, system="", temperature=0.4, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("bad json")
        if calls["n"] == 2:
            return {"questions": [{"stem": "broken"}]}
        return {"questions": [
            {"stem": f"Where does photosynthesis happen? ({calls['n']})",
             "options": ["Chloroplasts", "Nucleus", "Ribosomes", "Cell wall"], "correct_index": 0,
             "explanation": "Slide 2 says chloroplasts.", "source": "Slide 2", "difficulty": "easy"}]}

    core.study.use_ai = lambda: True
    core.ai.json = fake_json
    res = core.study.generate_questions(r.deck_id, 3)
    assert res["count"] == 3 and calls["n"] >= 3 and res["rejected"] >= 2


def test_quiz_rewards_leitner_and_logging(core, files):
    r = core.importer.import_file(files["pptx"], subject="Biology")
    core.study.generate_questions(r.deck_id, 5)
    s = core.quiz.start("deck", r.deck_id, n=5, seed=1)
    orders = set()
    t0 = time.perf_counter()
    for i in range(s.total):
        p = s.current
        orders.add(tuple(p.order))
        res = s.answer(p.correct_display)
        assert res.correct
        if s.has_next():
            s.next()
    assert (time.perf_counter() - t0) / s.total < 0.1  # NFR-09
    summary = s.finish()
    # 5 correct + 3 streak + 5 finish (ECO-01/02)
    assert summary.acorns == 5 + 3 + 5 and core.repo.balance() == 13
    assert summary.growth == 50 and core.repo.get_tree()["growth_points"] == 50
    assert core.repo.db.scalar("SELECT COUNT(*) FROM answers") == 5  # QZ-10
    assert all(q["leitner_box"] == 2 for q in core.repo.list_questions(r.deck_id)[:5])  # QZ-07
    assert core.repo.subject_growth() == {"Biology": 50}


def test_review_mistakes_mode(core, files):
    r = core.importer.import_file(files["pptx"])
    core.study.generate_questions(r.deck_id, 5)
    s = core.quiz.start("deck", r.deck_id, n=2, seed=3)
    wrong_id = s.current.question["id"]
    s.answer((s.current.correct_display + 1) % 4)
    s.next()
    s.answer(s.current.correct_display)
    s.finish()
    rev = core.quiz.start("review", r.deck_id)
    assert [q["id"] for q in rev.questions] == [wrong_id]  # QZ-08
    assert rev.questions[0]["leitner_box"] == 1


def _play(core, deck_id, n, right):
    """Answer a whole n-question quiz; right(i) says whether question i is answered correctly."""
    s = core.quiz.start("deck", deck_id, n=n, seed=2)
    for i in range(s.total):
        c = s.current.correct_display
        s.answer(c if right(i) else (c + 1) % 4)
        if s.has_next():
            s.next()
    return s.finish()


def test_all_wrong_quiz_chops_the_tree_down(core, files):
    """Easter egg: a whole quiz with every answer wrong chops the tree down to a seed. One right
    answer, an unfinished quiz or a quiz shorter than CHOP_MIN does not."""
    from www.services.quiz import CHOP_MIN
    r = core.importer.import_file(files["pptx"])
    core.study.generate_questions(r.deck_id, 6)
    assert not _play(core, r.deck_id, 4, lambda i: i == 3).all_wrong  # one right answer
    assert not _play(core, r.deck_id, CHOP_MIN - 1, lambda i: False).all_wrong  # too short
    s = core.quiz.start("deck", r.deck_id, n=4, seed=2)
    s.answer((s.current.correct_display + 1) % 4)
    assert not s.finish().all_wrong  # walked away after one question
    core.economy.cheat_grow()
    summary = _play(core, r.deck_id, 4, lambda i: False)
    assert summary.all_wrong and summary.completed and summary.total == 4
    balance = core.repo.balance()
    core.economy.chop_down()
    assert core.economy.state().stage_name == "Seed" and core.repo.balance() == balance  # acorns kept


def test_chop_down_frames(core):
    """The easter egg's layers: the tree comes off the backdrop, and the falling top rotates."""
    import dataclasses
    from PIL import Image
    from www.tree.render import PILPainter, Scene, draw_scene
    core.economy.cheat_grow()
    core.economy.cheat_grow()
    st = core.economy.state()
    scene = Scene(seed=st.seed, growth_points=st.growth_points, stage=st.stage, equipped=st.equipped)
    full, bare = Image.new("RGB", (400, 304)), Image.new("RGB", (400, 304))
    draw_scene(PILPainter(full, 0.4), scene)
    draw_scene(PILPainter(bare, 0.4), dataclasses.replace(scene, show_tree=False))
    assert full.tobytes() != bare.tobytes()  # show_tree=False really leaves the tree out
    from www.config import ASSETS_DIR
    for name in ("lumberjack.png", "axe_arm.png"):
        assert Image.open(ASSETS_DIR / "easter" / name).mode == "RGBA"


def test_easter_egg_sounds_are_mp3s():
    """Every clip the lumberjack easter egg plays exists and is a real MP3 (ID3 tag or MPEG frame)."""
    from www.ui import lumberjack
    clips = [v for k, v in vars(lumberjack).items() if k.endswith(("_SOUND", "_MUSIC")) and isinstance(v, Path)]
    assert clips
    for clip in clips:
        head = clip.read_bytes()[:3]
        assert head == b"ID3" or (head[0] == 0xFF and head[1] & 0xE0 == 0xE0), clip


def test_sfx_plays_and_stops(tmp_path, monkeypatch):
    from www.services import sfx
    started = []

    class FakeProc:
        def __init__(self, cmd, **_):
            started.append(cmd)
            self.killed = False

        def poll(self):
            return None if not self.killed else 0

        def kill(self):
            self.killed = True

    monkeypatch.setattr(sfx, "IS_WINDOWS", False)
    monkeypatch.setattr(sfx, "_init_mixer", lambda: False)  # test the command-line player, not pygame
    monkeypatch.setattr(sfx.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "aplay" else None)
    monkeypatch.setattr(sfx.subprocess, "Popen", FakeProc)
    from www.config import ASSETS_DIR
    clip = ASSETS_DIR / "easter" / "it_must_be_your_problem.mp3"
    assert sfx.play(clip) is True
    assert started == [["/usr/bin/aplay", str(clip)]]
    proc = sfx._proc
    sfx.stop()
    assert proc.killed and sfx._proc is None
    assert sfx.play(tmp_path / "nope.mp3") is False  # a missing file is silent, not an error


def test_background_music_falls_back_to_a_player(monkeypatch):
    """Without pygame's mixer, the music loops through a command-line player, and stop() ends it."""
    import threading
    from www.services import background_music as bm
    from www.config import ASSETS_DIR
    started, done = [], threading.Event()

    class FakeProc:
        def __init__(self, cmd, **_):
            started.append(cmd)
            self.ended = threading.Event()

        def wait(self):
            done.set()
            self.ended.wait(2)

        def poll(self):
            return 0 if self.ended.is_set() else None

        def terminate(self):
            self.ended.set()

    monkeypatch.setattr(bm, "pygame", None)
    monkeypatch.setattr(bm.sys, "platform", "darwin")
    monkeypatch.setattr(bm.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "afplay" else None)
    monkeypatch.setattr(bm.subprocess, "Popen", FakeProc)
    track = ASSETS_DIR / "music" / "background.mp3"
    assert bm.play(track, volume=0.25) is True
    assert done.wait(2) and started[0] == ["afplay", "-v", "0.25", str(track)]
    bm.stop()
    assert bm._stop.is_set() and bm._proc.poll() == 0


def test_create_your_own_quiz(core, tmp_path):
    """A home-made quiz becomes a deck whose questions quiz, check answers and point back to themselves."""
    from www.workers import FriendlyError
    q = {"stem": "  What do plants  take in? ", "options": ["Carbon dioxide", "Oxygen", "Helium", "Neon"],
         "correct_index": 0}
    deck_id = core.custom.create("My quiz", [q, {**q, "stem": "Again?", "correct_index": 2}], "Biology")
    deck = core.repo.get_deck(deck_id)
    assert deck["source_type"] == "custom" and deck["subject"] == "Biology"
    qs = core.repo.list_questions(deck_id)
    assert [x["stem"] for x in qs] == ["What do plants take in?", "Again?"]  # spaces tidied
    assert qs[0]["explanation"] == "The answer is Carbon dioxide." and qs[0]["source_ref"] == "Question 1"
    assert [c["slide_or_page"] for c in core.repo.get_chunks(deck_id)] == ["Question 1", "Question 2"]
    s = core.quiz.start("deck", deck_id, n=2, seed=1)
    assert s.answer(s.current.correct_display).correct
    bad = [({**q, "stem": ""}, "question text"), ({**q, "options": ["a", "b", "c"]}, "all 4"),
           ({**q, "options": ["a", "A", "b", "c"]}, "the same"), ({**q, "correct_index": None}, "right answer")]
    for question, words in bad:
        with pytest.raises(FriendlyError, match=words):
            core.custom.create("Bad", [q, question])
    with pytest.raises(FriendlyError, match="title"):
        core.custom.create(" ", [q])
    with pytest.raises(FriendlyError, match="at least one"):
        core.custom.create("Empty", [])
    # it can be shared like any deck: the pack must survive the receiver's checks, not just be built
    pack = core.packs.load_file(core.packs.save_json(core.packs.build(deck_id), tmp_path / "q.json"))
    copy = core.packs.import_pack(pack)
    assert [x["stem"] for x in core.repo.list_questions(copy)] == ["What do plants take in?", "Again?"]


def test_ground_colour_follows_water_except_in_snow():
    """Dry ground is olive and goes green again once watered; winter is snow whatever the water."""
    from www.tree.render import DRY_GROUND, GRASS, SNOW, Scene, ground_colour
    autumn = Scene(seed=1, growth_points=50, season="autumn")
    assert ground_colour(Scene(**{**autumn.__dict__, "health": "Wilting"})) == DRY_GROUND
    assert ground_colour(Scene(**{**autumn.__dict__, "health": "Thirsty"})) == GRASS
    for health in ("Dormant", "Healthy"):
        assert ground_colour(Scene(seed=1, growth_points=50, season="winter", health=health)) == SNOW


def test_classmates_on_other_eduroam_subnets_count_as_local(monkeypatch):
    """eduroam gives public addresses on many small subnets: a classmate on a neighbouring subnet of
    the same university block can connect; addresses outside it, or out on the internet, cannot."""
    import ipaddress
    from www.services import network as net
    monkeypatch.setattr(net, "_own_subnets", lambda: [ipaddress.ip_network("143.167.108.0/22")])
    monkeypatch.setitem(net._SUBNETS, "t", 0.0)
    assert net.is_local_address("143.167.110.9")  # same subnet
    assert net.is_local_address("143.167.117.137")  # another subnet, same university
    assert not net.is_local_address("143.168.0.1") and not net.is_local_address("8.8.8.8")
    assert net.is_local_address("192.168.1.20")  # home Wi-Fi addresses always count
    monkeypatch.setattr(net, "_own_subnets", lambda: [ipaddress.ip_network("192.168.1.0/24")])
    monkeypatch.setitem(net._SUBNETS, "t", 0.0)
    assert not net.is_local_address("143.167.117.137")  # at home, the university isn't local


def test_shop_balance_never_negative(core):
    from www.workers import FriendlyError
    with pytest.raises(FriendlyError):
        core.economy.buy("birdhouse")  # ECO-10
    assert core.repo.balance() == 0
    core.repo.finish_quiz([(30, "test")], 0)
    core.economy.buy("birdhouse")
    assert "birdhouse" in core.repo.equipped_items()
    assert core.repo.balance() == 15
    core.economy.equip("birdhouse", False)
    assert "birdhouse" not in core.repo.equipped_items()  # ECO-08
    with pytest.raises(FriendlyError, match="unlocks"):
        core.economy.buy("owl")  # ECO-09
    assert core.economy.rebuild_balance_check()["balance"] == core.repo.balance()  # ECO-11


def test_water_drain_wilting_and_recovery(core):
    from www.services.economy import health_state
    core.repo.set_water(80, core.repo.now())
    assert core.economy.state().health == "Healthy"
    core.economy.fast_forward(1.5)  # HLT-08
    assert 49 <= core.economy.state().water <= 51 and core.economy.state().health == "Thirsty"
    core.economy.fast_forward(5)
    st = core.economy.state()
    assert st.water == 0 and st.health == "Dormant"
    gp = st.growth_points
    core.repo.finish_quiz([(20, "t")], 0)
    core.economy.buy("water_rain")
    st = core.economy.state()
    assert st.health == "Healthy" and st.growth_points == gp  # HLT-06
    assert [health_state(w) for w in (61, 60, 30, 29, 1, 0)] == \
        ["Healthy", "Thirsty", "Thirsty", "Wilting", "Wilting", "Dormant"]


def test_holiday_mode(core):
    core.repo.set_water(80, core.repo.now())
    core.economy.set_holiday(3)
    core.economy.fast_forward(2)
    assert core.economy.state().water == pytest.approx(80, abs=0.1)  # HLT-09
    core.economy.fast_forward(2)
    assert core.economy.state().water == pytest.approx(60, abs=0.5)


def test_tree_deterministic_and_fast():
    from www.tree.lsystem import build
    from www.tree.render import Scene, render_png
    a, b = build(7, 300), build(7, 300)
    assert [(s.x2, s.y2) for s in a.segments] == [(s.x2, s.y2) for s in b.segments]  # TREE-07
    c = build(8, 300)
    assert [(s.x2, s.y2) for s in a.segments] != [(s.x2, s.y2) for s in c.segments]  # TREE-04
    small, big = build(7, 50), build(7, 500)
    assert len(big.segments) > len(small.segments)  # TREE-02
    img = render_png(Scene(7, 800, "Healthy", 5, ["owl", "hat", "lanterns", "fairy_lights"]), 600)
    assert img.size[0] == 600


def test_tree_canvas_under_200ms():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    from www.tree.render import Scene, render_to_canvas
    cv = tk.Canvas(root, width=900, height=680)
    times = []
    for _ in range(3):
        _, ms = render_to_canvas(cv, Scene(7, 2500, "Healthy", 5,
                                           ["owl", "hat", "lanterns", "fairy_lights", "butterflies"]), 900, 680)
        times.append(ms)
    root.destroy()
    assert min(times) < 200  # TREE-12


def test_study_pack_roundtrip_json_and_png(core, files, tmp_path):
    r = core.importer.import_file(files["pptx"])
    core.study.deck_summary(r.deck_id, "short")
    core.study.key_terms(r.deck_id)
    core.study.generate_questions(r.deck_id, 5)
    pack = core.packs.build(r.deck_id)
    assert "source_file" not in pack  # NET-12
    png = core.packs.save_png(pack, tmp_path / "tree.png")
    loaded = core.packs.load_file(png)  # NET-13
    assert loaded["deck"]["title"] == pack["deck"]["title"] and loaded["tree"]["seed"] == 42
    new_id = core.packs.import_pack(loaded)
    assert len(core.repo.list_questions(new_id)) == len(pack["questions"])
    assert core.repo.get_deck(new_id)["shared_by"] == "Tester"
    saved = core.packs.save_json(pack, tmp_path / "Biology.json")  # packs are saved as .www.json
    assert saved.name == "Biology.www.json"
    assert core.packs.save_json(pack, tmp_path / "Biology.www.json").name == "Biology.www.json"
    assert core.packs.load_file(saved)["deck"]["title"] == pack["deck"]["title"]


def test_pack_validation_rejects_bad_input():
    from www.services import studypack
    with pytest.raises(studypack.PackError):
        studypack.decode(b"x" * (5 * 1024 * 1024 + 1))  # NET-05
    with pytest.raises(studypack.PackError):
        studypack.decode(b'{"format": "something else"}')
    with pytest.raises(studypack.PackError):
        studypack.decode(json.dumps({"format": studypack.FORMAT, "version": 1, "sender": {"name": "x"},
                                     "deck": {"title": "t"}, "questions": [{"stem": "no options"}]}).encode())


def test_backup_and_delete(core, files, tmp_path):
    from www import config
    core.importer.import_file(files["pptx"])
    out = core.profile.export_backup(tmp_path / "b")
    assert out.suffix == ".wwwbackup" and core.profile.check_backup(out)["format"]
    info = core.profile.data_info()
    assert info["folder"] == str(config.DATA_DIR)
    core.db.close()
    core.profile.delete_all_data()
    assert not config.DB_PATH.exists()
    core.profile.restore_backup_file(out)
    assert config.DB_PATH.exists()
    from www.storage import Database, Repository
    db = Database(config.DB_PATH)
    assert len(Repository(db).list_decks()) == 1
    db.close()
    core.db = Database(":memory:")  # so the fixture can close cleanly


def test_network_address_rules():
    from www.services.network import is_local_address
    assert is_local_address("192.168.1.5") and is_local_address("172.20.10.2") and is_local_address("169.254.1.1")
    assert not is_local_address("8.8.8.8") and not is_local_address("1.1.1.1")  # NET-09


def test_peer_server_offer_and_tree(core, files):
    """Spin up the peer server on this machine and talk to it over loopback."""
    import threading
    from www.services import network as net
    r = core.importer.import_file(files["pptx"])
    core.study.generate_questions(r.deck_id, 5)
    got = []
    svc = net.NetworkService(core.repo, core.economy, core.packs, post=lambda cb: cb())
    svc.on_incoming_pack = lambda pack, desc, addr: got.append(desc)
    core.repo.set_setting("sharing", "1")
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), net._make_handler(svc))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        assert net.fetch_json("127.0.0.1", port, "/hello")["app"] == "woodwildweb"
        tree = net.fetch_json("127.0.0.1", port, "/tree")
        assert set(tree) == {"seed", "growth_points", "water", "health", "equipped", "name", "subject_growth"}
        assert net.fetch_json("127.0.0.1", port, "/decks") == []
        svc.set_offered(r.deck_id, True)
        assert net.fetch_json("127.0.0.1", port, "/decks")[0]["id"] == r.deck_id
        pack = core.packs.build(r.deck_id)
        resp = net.post_json("127.0.0.1", port, "/offer", net.studypack.encode(pack))
        assert "accept" in resp["message"] and got and got[0]["questions"] == 5  # NET-04
        core.repo.set_setting("sharing", "0")
        with pytest.raises(Exception):
            net.fetch_json("127.0.0.1", port, "/hello")  # NET-06
    finally:
        srv.shutdown()


def test_demo_cheats(core):
    """Demo cheats: acorns go through the ledger; growth steps through every stage, then stops."""
    from www.services import economy as eco
    eco_ = core.economy
    start = core.repo.balance()
    assert eco_.cheat_acorns(1000) == start + 1000
    assert eco_.rebuild_balance_check()["balance"] == core.repo.balance()  # still the ledger's sum
    names = [eco_.cheat_grow() for _ in range(len(eco.STAGES) - 1)]
    assert names == [n for n, _ in eco.STAGES[1:]]
    with pytest.raises(Exception):
        eco_.cheat_grow()  # already Ancient
    # dress the (Ancient) tree up, then go back to a seed: decorations come off but stay owned
    for item in ("owl", "birdhouse", "butterflies", "pot_terracotta", "pal_silver", "bg_night"):
        eco_.buy(item)
    removed = eco_.cheat_reset_growth()
    eq = set(core.repo.equipped_items())
    assert eco_.state().stage_name == "Seed"
    assert not eq & {"owl", "birdhouse", "butterflies", "pal_silver"}  # nothing hangs off a seed
    assert {"pot_terracotta", "bg_night", "pal_forest"} <= eq  # pot, scenery and starter palette stay
    assert removed == 4 and all(core.repo.owns(i) for i in ("owl", "pal_silver"))
    assert eco_.cheat_wilt() == eco.WILTING


def test_silent_classmate_is_dropped(core, monkeypatch):
    """A laptop that loses Wi-Fi never says goodbye: it must disappear after MISSES_TO_DROP checks,
    and the classmate's own id must match, so the list is the same on every device."""
    import socket
    from www.services import network as net
    svc = net.NetworkService(core.repo, core.economy, core.packs, post=lambda cb: cb())
    monkeypatch.setattr(net, "local_ip", lambda: "10.0.0.5")
    svc.ip, svc.server = "10.0.0.5", object()  # pretend sharing is running on 10.0.0.5
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    free_port = s.getsockname()[1]
    s.close()  # nothing listens here any more
    svc.peers["abc"] = {"key": "abc", "name": "Harry", "stage": "Seed", "address": "127.0.0.1",
                        "port": free_port, "last_seen": 0, "misses": 0, "manual": False}
    svc.check_now()
    assert [p["name"] for p in svc.peer_list()] == ["Harry"]  # one miss can be a blip
    svc.check_now()
    assert svc.peer_list() == []
    svc.server = None


def test_volume_levels_and_quieter_voice(core, tmp_path):
    """Settings → Sound & music: levels are saved, master and mute apply to everything, and a voice
    clip below 100% plays from a scaled copy."""
    import array
    import wave
    from www.services import volume
    from www.services.tts import at_volume
    volume.load(core.repo)
    volume.set_level("music", 0.5)
    volume.set_level("master", 0.5)
    assert volume.get("music") == 0.25 and volume.get("effects") == 0.5
    volume.set_muted(True)
    assert volume.get("voice") == 0
    volume.set_muted(False)
    volume.load(core.repo)  # read back from the database
    assert volume.level("music") == 0.5 and not volume.muted()
    clip = tmp_path / "s.wav"
    with wave.open(str(clip), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
        w.writeframes(array.array("h", [1000, -2000, 3000]).tobytes())
    assert at_volume(clip, 1.0) == clip
    quiet = at_volume(clip, 0.5)
    with wave.open(str(quiet), "rb") as w:
        assert list(array.array("h", w.readframes(3))) == [500, -1000, 1500]
    for k in volume.KINDS:  # leave the module as other tests expect it
        volume.set_level(k, 1.0)


def test_tts_sentence_split():
    from www.services.tts import split_sentences
    s = split_sentences("• First point. [Slide 2]\n• Second point! Third? ")
    assert s == ["First point.", "Second point!", "Third?"]


def test_offline_summary_covers_deck_and_regenerate_changes_it(core, files):
    """SUM-01/07: the offline summary spans the lecture, skips lecturer notes, and Regenerate
    gives a different version instead of the same text."""
    r = core.importer.import_file(files["pptx"])
    first = core.study.deck_summary(r.deck_id, "short")["text"]
    assert first.count("•") == 5
    assert len({line.rsplit("[", 1)[1] for line in first.splitlines()}) == 5  # 5 different slides
    assert "Photosynthesis is the process" in first and "Stress that" not in first
    second = core.study.deck_summary(r.deck_id, "short", regenerate=True)["text"]
    assert second != first and second.count("•") == 5
    assert core.study.deck_summary(r.deck_id, "short")["text"] == second  # saved (SUM-05)


def test_wrong_ai_answer_is_caught():
    """NFR-13: a model-marked answer its cited slide doesn't support is rejected."""
    from www.services.questions import answer_supported
    src = "Chlorophyll is a green pigment that absorbs red and blue light. Leaves look green."
    q = {"stem": "What is the role of chlorophyll?", "correct_index": 2,
         "options": ["To absorb red and blue light", "To reflect green light", "To split water molecules",
                     "To produce ATP"]}
    assert not answer_supported(q, src)
    assert answer_supported({**q, "correct_index": 0}, src)


def test_pdf_pages_render_and_cache(core, files, tmp_path):
    """Slides tab: a PDF deck's pages are drawn once, cached, and still shown if the PDF moves."""
    import shutil
    pdf = shutil.copy(files["pdf"], tmp_path / "moving.pdf")
    r = core.importer.import_file(pdf)
    assert core.pages.status(r.deck_id) == "can_render"
    paths = core.pages.render(r.deck_id)
    assert paths and all(p.exists() and p.suffix == ".png" for p in paths.values())
    Path(pdf).unlink()  # the original moves away: the cached pictures are still there
    assert core.pages.status(r.deck_id) == "ready"
    assert core.pages.render(r.deck_id).keys() == paths.keys()
    pptx = core.importer.import_file(files["pptx"])
    assert core.pages.status(pptx.deck_id) == "text_only"


def test_backup_hidden_in_tree_picture(core, files, tmp_path):
    """The tree picture is the save file: a whole backup hidden in its pixels restores exactly."""
    import pytest
    from PIL import Image
    from www.services import treepic
    from www.services.profile import ProfileService
    from www.services.studypack import PackError
    from www.workers import FriendlyError
    r = core.importer.import_file(files["pptx"])
    core.study.generate_questions(r.deck_id, 5)
    scene_state = core.economy.state()
    from www.tree.render import Scene
    scene = Scene(scene_state.seed, scene_state.growth_points, scene_state.health, scene_state.stage,
                  scene_state.equipped, scene_state.subject_growth)
    pic = core.profile.export_backup_picture(tmp_path / "tree.jpg", scene, "Sam's Wood Wild Web Tree")
    assert pic.suffix == ".png"  # never a lossy format
    with Image.open(pic) as img:
        assert img.size[0] == 1600
    unpacked = ProfileService.backup_from_picture(pic, tmp_path / "out.wwwbackup")
    assert ProfileService.check_backup(unpacked)["format"] == "woodwildweb.backup"
    with pytest.raises(PackError, match="whole-library backup"):  # dropped in the Library by mistake
        core.packs.load_file(pic)
    # a resized copy (as chat apps do) is reported as damaged, never restored wrongly
    with Image.open(pic) as img:
        img.resize((800, 608)).save(tmp_path / "shrunk.png")
    with pytest.raises(FriendlyError):
        ProfileService.backup_from_picture(tmp_path / "shrunk.png", tmp_path / "x.wwwbackup")
    # an ordinary picture has nothing hidden in it
    Image.new("RGB", (400, 300), "white").save(tmp_path / "plain.png")
    with pytest.raises(FriendlyError, match="doesn't have a backup"):
        ProfileService.backup_from_picture(tmp_path / "plain.png", tmp_path / "y.wwwbackup")
    assert treepic.capacity(1600, 1216) > 1_000_000
    # restoring brings the questions back
    deck_count = len(core.repo.list_decks())
    core.close()
    ProfileService.restore_backup_file(unpacked)
    from www.services import Core
    again = Core()
    assert len(again.repo.list_decks()) == deck_count and len(again.repo.list_questions(r.deck_id)) == 5
    again.close()
