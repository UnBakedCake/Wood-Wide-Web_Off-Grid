"""Plain-language explanations of each screen: the header subtitle, the first-visit tip and the
"?" help window all come from here, so the wording stays in one place."""
from __future__ import annotations

# screen -> (header title, one-line subtitle, first-visit tip, [(feature, explanation), ...])
SCREENS: dict[str, tuple[str, str, str, list[tuple[str, str]]]] = {
    "tree": (
        "🌳 Your tree", "It grows every time you answer a question correctly.",
        "This is your tree. Answer quiz questions to grow it, and keep it watered so it stays green.",
        [
            ("Growing", "Every right answer adds growth points. Your tree moves from Seed to Sapling and on up "
                        "to Ancient, and branches take your subjects' colours."),
            ("Water", "Water drains a little each day. Answering questions or buying water from the Shop tops it "
                      "up. A thirsty tree droops and drops leaves, but it never dies."),
            ("Acorns", "You earn acorns for right answers, streaks and finished quizzes. Spend them in the Shop."),
            ("Demo controls", "The Demo arrow under the tree lets you fast-forward the app's clock to show the "
                              "tree getting thirsty, then reset it. Its test cheats add free acorns, grow the "
                              "tree to its next stage, wilt it, or shrink it back to a seed (decorations come "
                              "off, but you keep them)."),
            ("Save picture", "Saves a picture of your tree with your whole library hidden inside it, so the "
                             "picture is also your backup: Settings → Restore backup brings everything back "
                             "from it. Keep it private, and send it as a file, since chat apps that shrink "
                             "pictures break the backup."),
        ],
    ),
    "library": (
        "📚 Library", "Your lecture files, turned into summaries and questions.",
        "Drag a PowerPoint, PDF or Word file here (or press Import) to turn it into a deck you can study.",
        [
            ("Import", "Add .pptx, .pdf or .docx lecture files, or a whole folder. They are read on this laptop; "
                       "nothing is uploaded."),
            ("Decks", "Click a deck to see its summary, key terms, slides and questions."),
            ("Summaries", "The local AI writes a short, medium or detailed summary. Each point links back to its "
                          "slide. You can have it read aloud or export it."),
            ("Flashcards", "In a deck's Key terms tab, press Flashcards to test yourself on each term. Mark "
                           "each card Got it or Missed it, then review the ones you missed. It's practice only, "
                           "so it never changes your acorns or tree."),
            ("Slides", "PDF decks show the real pages, one at a time: use Previous / Next or the arrow keys. "
                       "Switch to Text to see just the words."),
            ("Questions", "Generate multiple-choice questions from a deck, then quiz yourself on them. Flag any "
                          "bad question and it is hidden and can be replaced."),
            ("Study packs", "Press Export on any deck to save it as a study pack (.www.json, or hidden in a "
                            "tree picture) and send it to someone. Open study pack opens one a classmate "
                            "sent you."),
            ("Create a quiz", "Write a quiz yourself, without a lecture file: add questions, fill in four "
                              "options for each and choose the right one. It's saved as a deck you can quiz, "
                              "share and back up like any other."),
        ],
    ),
    "quiz": (
        "❓ Quiz", "Practise with questions made from your lectures.",
        "Pick a deck and press Start. If a deck has no questions yet, you'll be offered to write some first.",
        [
            ("Modes", "One deck quizzes a single lecture. Review mistakes brings back questions you got wrong. "
                      "Mixed shuffles questions from every deck or one subject."),
            ("Answering", "Click an option or press 1–4 / A–D. Press Enter for the next question and R to hear "
                          "it read aloud."),
            ("Rewards", "Right answers grow your tree and earn acorns. Streaks and finishing a quiz earn bonuses."),
            ("Spaced repetition", "Questions you know come back less often; ones you miss come back sooner."),
        ],
    ),
    "shop": (
        "🛒 Shop", "Spend acorns on water and decorations for your tree.",
        "Acorns you earn from quizzes can be spent here. Water keeps your tree healthy.",
        [
            ("Water", "Buying water tops up your tree straight away."),
            ("Decorations", "Birdhouses, lanterns, creatures, pots and backgrounds. Buy once, then put them on "
                            "or take them off whenever you like."),
            ("No real money", "Acorns can only be earned by studying. There is nothing to buy with real money."),
        ],
    ),
    "nearby": (
        "🍄 Nearby", "Share decks with classmates on the same Wi-Fi.",
        "Turn sharing on to see classmates' trees and swap study packs over your local network.",
        [
            ("Sharing", "Off until you turn it on. Only devices on your own network can see you; nothing goes "
                        "over the internet."),
            ("Classmates", "See nearby trees, browse the decks they offer and pull one to your Library. "
                           "Everyone is checked every few seconds: a classmate who leaves or loses Wi-Fi "
                           "disappears within about 10 seconds, on every laptop."),
            ("Sending", "Send a deck to a classmate. They always choose whether to accept it."),
            ("Group quiz", "Host a quiz everyone nearby answers together, with a shared team score."),
            ("Connect by IP", "If your network blocks discovery (some university Wi-Fi does), type a "
                              "classmate's address instead."),
        ],
    ),
    "stats": (
        "📈 Stats", "How your studying is going.",
        "Your answers, streaks and progress per deck appear here as you take quizzes.",
        [
            ("Activity", "Questions answered and accuracy over time."),
            ("Per deck", "How well you know each lecture, so you can see what to revise next."),
        ],
    ),
    "settings": (
        "⚙︎ Settings", "Make the app comfortable to use, and see where your data lives.",
        "Change the theme, text size and voice here, or switch on the dyslexia-friendly font.",
        [
            ("Reading", "Light or dark theme, four text sizes and a dyslexia-friendly font."),
            ("Local AI", "Choose the model. Low-spec mode turns the AI off and uses the offline tools instead."),
            ("Voice", "Pick a voice and reading speed for read-aloud."),
            ("Sound & music", "Set the overall volume, and separately the background music, sound effects and "
                              "reading voice, or mute everything with one switch."),
            ("Your data", "Everything is stored in one folder on this laptop. Back it up, restore it or delete "
                          "it all here."),
            ("Tree picture backup", "Save backup as tree picture hides your whole library inside a picture of "
                                    "your tree. Restore backup on any laptop brings it all back from that picture. "
                                    "Keep it private, and send it as a file: chat apps that shrink pictures break it."),
        ],
    ),
}

# hover tips for the header and sidebar
TIPS = {
    "acorns": "Acorns: earned by answering questions. Spend them in the Shop.",
    "water": "Water: drains a little each day. Quizzes and Shop water top it up.",
    "health": "How your tree is doing, and how big it has grown.",
    "help": "What can I do on this screen?",
}


def show_help(app, screen: str) -> None:
    """The "?" window: what each part of the current screen does, in plain words."""
    from . import theme as T
    from .widgets import Btn, Dialog, Label
    from .icons import split_icon
    title, subtitle, _tip, features = SCREENS[screen]
    d = Dialog(app, f"Help — {split_icon(title)[1]}", width=520)
    Label(d.body, title, "h2").pack(anchor="w")
    Label(d.body, subtitle, "body", color=T.MUTED, wrap=480).pack(anchor="w", pady=(2, 12))
    for name, text in features:
        Label(d.body, name, "h3").pack(anchor="w", pady=(6, 0))
        Label(d.body, text, "body", wrap=480).pack(anchor="w")
    Label(d.body, "Hover over the acorns, water and buttons for quick tips. Everything runs on this laptop.",
          "small", wrap=480).pack(anchor="w", pady=(14, 10))
    b = Btn(d.body, "Got it", lambda: d.close(True), width=110)
    b.pack(anchor="e")
    d.focus_target = b._canvas
    d.bind("<Return>", lambda e: d.close(True))
    d.show()


class FirstVisitTip:
    """A friendly card in the corner showing the current screen's tip until the user dismisses it.
    "Got it" (or "Tell me more", which also opens the full help) hides it on every screen for good."""

    def __init__(self, app):
        self.app = app
        self.frame = None

    def maybe_show(self, screen: str) -> None:
        self.hide()
        # one app-wide flag: dismissing the card on any screen hides it on every screen
        key = "tips_dismissed"
        if screen not in SCREENS or self.app.setting(key, "0") == "1":
            return
        import customtkinter as ctk
        from . import theme as T
        from .widgets import Btn, Label
        _title, _sub, text, _features = SCREENS[screen]
        f = ctk.CTkFrame(self.app.container, fg_color=T.SURFACE, bg_color=T.BG, corner_radius=14, border_width=2,
                         border_color=T.ACCENT)
        Label(f, "👋  New here?", "h3").pack(anchor="w", padx=16, pady=(12, 2))
        Label(f, text, "body", wrap=300).pack(anchor="w", padx=16)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(10, 12))

        def done():
            self.app.core.repo.set_setting(key, "1")
            self.hide()

        def more():
            done()
            show_help(self.app, screen)

        Btn(row, "Got it", done, width=90).pack(side="right", padx=4)
        Btn(row, "Tell me more", more, "ghost", width=110).pack(side="right")
        f.place(relx=1.0, rely=1.0, x=-20, y=-20, anchor="se")
        f.lift()
        self.frame = f

    def hide(self) -> None:
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
