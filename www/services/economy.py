"""Acorns, shop, growth stages, water and health (ECO-*, HLT-*, TREE-02/05)."""
from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from typing import Optional

from .. import config
from ..storage import InsufficientAcorns, Repository
from ..workers import FriendlyError

# ---------------------------------------------------------------- growth
GROWTH_PER_CORRECT = 10
STAGES = [  # (name, min growth points) – TREE-05
    ("Seed", 0),
    ("Sprout", 10),
    ("Sapling", 50),
    ("Young tree", 120),
    ("Mature tree", 250),
    ("Ancient tree", 500),
]
SEED, SPROUT, SAPLING, YOUNG, MATURE, ANCIENT = range(6)


def stage_index(points: int) -> int:
    idx = 0
    for i, (_, need) in enumerate(STAGES):
        if points >= need:
            idx = i
    return idx


def stage_name(points: int) -> str:
    return STAGES[stage_index(points)][0]


def next_stage(points: int) -> Optional[tuple[str, int]]:
    i = stage_index(points)
    if i + 1 < len(STAGES):
        return STAGES[i + 1][0], STAGES[i + 1][1] - points
    return None


# ---------------------------------------------------------------- health
HEALTHY, THIRSTY, WILTING, DORMANT = "Healthy", "Thirsty", "Wilting", "Dormant"
HEALTH_ICONS = {HEALTHY: "🌳", THIRSTY: "💧", WILTING: "🥀", DORMANT: "💤"}


def health_state(water: float) -> str:
    """HLT-04: Healthy (>60), Thirsty (30-60), Wilting (1-29), Dormant (0)."""
    if water <= 0.5:
        return DORMANT
    if water < 30:
        return WILTING
    if water <= 60:
        return THIRSTY
    return HEALTHY


# ------------------------------------------------------------------ shop
# Every accessory has a slot: branch, ground or sky (ECO-08). Palette, background and pot are
# exclusive slots (only one equipped at a time).
CATALOG: list[dict] = [
    # consumables (ECO-05)
    {"id": "water_can", "name": "Watering can", "category": "water", "slot": "consumable", "price": 3,
     "description": "+35 water"},
    {"id": "water_rain", "name": "Rain cloud", "category": "water", "slot": "consumable", "price": 8,
     "description": "Fill water to 100"},
    # accessories at launch (ECO-06)
    {"id": "birdhouse", "name": "Birdhouse", "category": "accessory", "slot": "branch", "price": 15,
     "description": "A cosy wooden birdhouse"},
    {"id": "swing", "name": "Swing", "category": "accessory", "slot": "branch", "price": 20,
     "description": "A rope swing", "unlock_stage": SAPLING},
    {"id": "lanterns", "name": "Lanterns", "category": "accessory", "slot": "branch", "price": 25,
     "description": "Paper lanterns that glow"},
    {"id": "mushrooms", "name": "Mushrooms", "category": "accessory", "slot": "ground", "price": 10,
     "description": "Friendly fungi — the original Wood Wide Web"},
    {"id": "owl", "name": "Owl", "category": "creature", "slot": "branch", "price": 40,
     "description": "A wise old owl", "unlock_stage": YOUNG},
    {"id": "fairy_lights", "name": "Fairy lights", "category": "accessory", "slot": "branch", "price": 30,
     "description": "Twinkly lights strung through the branches"},
    {"id": "hat", "name": "Top hat", "category": "accessory", "slot": "branch", "price": 12,
     "description": "A very dapper hat for the tree"},
    # creatures (ECO-07)
    {"id": "squirrel", "name": "Squirrel", "category": "creature", "slot": "ground", "price": 18,
     "description": "Guards your acorns"},
    {"id": "butterflies", "name": "Butterflies", "category": "creature", "slot": "sky", "price": 14,
     "description": "A flutter of butterflies"},
    {"id": "robin", "name": "Robin", "category": "creature", "slot": "branch", "price": 16,
     "description": "A cheerful robin", "unlock_stage": SAPLING},
    {"id": "hedgehog", "name": "Hedgehog", "category": "creature", "slot": "ground", "price": 16,
     "description": "A snuffly hedgehog"},
    {"id": "fireflies", "name": "Fireflies", "category": "creature", "slot": "sky", "price": 22,
     "description": "Glowing fireflies", "unlock_stage": MATURE},
    # pots or ground (ECO-07)
    {"id": "ground_grass", "name": "Grassy meadow", "category": "ground", "slot": "pot", "price": 0,
     "description": "Soft green grass"},
    {"id": "ground_moss", "name": "Mossy stones", "category": "ground", "slot": "pot", "price": 12,
     "description": "A ring of mossy stones"},
    {"id": "pot_terracotta", "name": "Terracotta pot", "category": "ground", "slot": "pot", "price": 15,
     "description": "A classic clay pot"},
    {"id": "ground_flowers", "name": "Wildflower bed", "category": "ground", "slot": "pot", "price": 20,
     "description": "Bluebells and daisies"},
    # leaf colour palettes (ECO-07)
    {"id": "pal_forest", "name": "Forest green", "category": "palette", "slot": "palette", "price": 0,
     "description": "Classic greens"},
    {"id": "pal_blossom", "name": "Cherry blossom", "category": "palette", "slot": "palette", "price": 25,
     "description": "Pink blossom leaves"},
    {"id": "pal_autumn", "name": "Autumn fire", "category": "palette", "slot": "palette", "price": 25,
     "description": "Reds and golds all year"},
    {"id": "pal_silver", "name": "Silver birch", "category": "palette", "slot": "palette", "price": 30,
     "description": "Pale silver-green", "unlock_stage": YOUNG},
    # backgrounds (ECO-07)
    {"id": "bg_day", "name": "Daytime", "category": "background", "slot": "background", "price": 0,
     "description": "Blue sky"},
    {"id": "bg_sunset", "name": "Sunset", "category": "background", "slot": "background", "price": 15,
     "description": "Golden hour"},
    {"id": "bg_night", "name": "Night", "category": "background", "slot": "background", "price": 20,
     "description": "Stars and a moon"},
    {"id": "bg_snow", "name": "Snow", "category": "background", "slot": "background", "price": 20,
     "description": "A winter scene"},
]
FREE_STARTERS = ["ground_grass", "pal_forest", "bg_day"]
EXCLUSIVE_SLOTS = {"pot", "palette", "background"}
WATER_AMOUNT = {"water_can": 35.0, "water_rain": 100.0}

# ------------------------------------------------------------- rewards
ACORN_PER_CORRECT = 1  # ECO-01
ACORN_QUIZ_BONUS = 5  # ECO-02
ACORN_STREAK_BONUS = 3
STREAK_LEN = 5


@dataclass
class TreeState:
    name: str
    seed: int
    growth_points: int
    water: float
    health: str
    stage: int
    stage_name: str
    planted_at: float
    holiday_until: float
    balance: int
    equipped: list[str]
    subject_growth: dict[str, int]

    def to_public(self) -> dict:
        """Only what NET-07 allows to leave the device."""
        return {"seed": self.seed, "growth_points": self.growth_points, "water": round(self.water, 1),
                "health": self.health, "equipped": self.equipped, "name": self.name,
                "subject_growth": self.subject_growth}


class Economy:
    def __init__(self, repo: Repository):
        self.repo = repo
        repo.seed_items(CATALOG)

    # ------------------------------------------------------------- profile
    def has_tree(self) -> bool:
        return self.repo.get_tree() is not None

    def plant(self, tree_name: str, display_name: str, seed: Optional[int] = None) -> int:
        """First run (PRF-01). Each tree gets its own random seed (TREE-04)."""
        seed = seed if seed is not None else random.SystemRandom().randrange(1, 2**31 - 1)
        self.repo.create_tree(seed, tree_name.strip() or "My tree")
        self.repo.set_setting("display_name", display_name.strip() or "A student")
        with self.repo.db.tx() as c:
            for item in FREE_STARTERS:
                self.repo.add_to_inventory(c, item)
        for item in FREE_STARTERS:
            self.repo.set_equipped(item, True, self.repo.get_item(item)["slot"])
        return seed

    # --------------------------------------------------------------- water
    def apply_drain(self) -> float:
        """Drain water from elapsed time since the last update (HLT-02). No background process:
        called on open and whenever the tree is shown. Holiday mode pauses the drain (HLT-09)."""
        t = self.repo.get_tree()
        if not t:
            return 0.0
        now = self.repo.now()
        start = t["last_water_update"]
        if now <= start:
            return t["water"]
        holiday = t["holiday_until"] or 0
        drain_from = max(start, min(holiday, now)) if holiday > start else start
        days = max(0.0, now - drain_from) / 86400.0
        water = max(0.0, t["water"] - days * config.WATER_DRAIN_PER_DAY)
        self.repo.set_water(water, now)
        return water

    def fast_forward(self, days: float) -> float:
        """Demo control: jump the app's clock forward (HLT-08)."""
        self.apply_drain()
        self.repo.add_time_offset(days * 86400)
        return self.apply_drain()

    def reset_clock(self) -> None:
        self.apply_drain()
        self.repo.set_setting("time_offset", "0")
        self.repo._offset_cache = None
        t = self.repo.get_tree()
        if t:
            self.repo.set_water(t["water"], self.repo.now())

    # ------------------------------------------------- demo / testing cheats
    def cheat_acorns(self, amount: int) -> int:
        """Demo control: free acorns for testing the shop. Logged in the ledger as a demo entry."""
        self.repo.demo_add_acorns(amount, "Demo: free acorns")
        return self.repo.balance()

    def cheat_grow(self) -> str:
        """Demo control: grow straight to the next stage. Returns the new stage name."""
        gp = self.repo.get_tree()["growth_points"]
        nxt = next_stage(gp)
        if nxt is None:
            raise FriendlyError("Your tree is already an Ancient tree — it can't grow any further.")
        self.repo.demo_set_growth(gp + nxt[1])
        return nxt[0]

    def cheat_reset_growth(self) -> int:
        """Demo control: back to a seed, to watch it grow again. A seed has no branches, so every
        accessory and creature comes off, and anything locked above Seed goes back to the free
        starter. Everything stays owned. Returns how many items were taken off."""
        self.repo.demo_set_growth(0)
        removed = 0
        for item_id in self.repo.equipped_items():
            item = self.repo.get_item(item_id)
            if not item:
                continue
            if item["slot"] in ("branch", "ground", "sky") or item["unlock_stage"] > SEED:
                self.equip(item_id, False)  # exclusive slots fall back to their free starter
                removed += 1
        return removed

    def chop_down(self) -> int:
        """The easter egg: a whole quiz with every answer wrong gets the tree chopped down. It
        starts again from a seed, exactly like the demo reset: acorns and items are kept."""
        return self.cheat_reset_growth()

    def cheat_wilt(self) -> str:
        """Demo control: drain the water so the tree wilts straight away. Returns the new health."""
        self.apply_drain()
        self.repo.set_water(15.0, self.repo.now())
        return self.state().health

    def set_holiday(self, days: int) -> None:
        self.apply_drain()
        self.repo.set_holiday(self.repo.now() + days * 86400 if days > 0 else 0)

    # --------------------------------------------------------------- state
    def state(self) -> TreeState:
        water = self.apply_drain()
        t = self.repo.get_tree()
        gp = t["growth_points"]
        return TreeState(
            name=t["name"], seed=t["seed"], growth_points=gp, water=water, health=health_state(water),
            stage=stage_index(gp), stage_name=stage_name(gp), planted_at=t["planted_at"],
            holiday_until=t["holiday_until"], balance=self.repo.balance(),
            equipped=self.repo.equipped_items(), subject_growth=self.repo.subject_growth(),
        )

    def tree_age_days(self) -> int:
        t = self.repo.get_tree()
        return int((self.repo.now() - t["planted_at"]) // 86400) if t else 0

    # ---------------------------------------------------------------- shop
    def shop(self) -> list[dict]:
        stage = stage_index(self.repo.get_tree()["growth_points"])
        items = self.repo.list_items()
        for i in items:
            i["locked"] = i["unlock_stage"] > stage
            i["unlock_name"] = STAGES[i["unlock_stage"]][0]
        return items

    def buy(self, item_id: str) -> str:
        item = self.repo.get_item(item_id)
        if not item:
            raise FriendlyError("That item isn't in the shop.")
        stage = stage_index(self.repo.get_tree()["growth_points"])
        if item["unlock_stage"] > stage:  # ECO-09
            raise FriendlyError(f"{item['name']} unlocks when your tree is a {STAGES[item['unlock_stage']][0]}.")
        if item["slot"] == "consumable":
            self.apply_drain()
            amount = WATER_AMOUNT[item_id]
            try:
                self.repo.spend(item["price"], f"Bought {item['name']}",
                                then=lambda c: self.repo.add_water_direct(c, amount))
            except InsufficientAcorns as exc:
                raise FriendlyError(f"Not enough acorns yet. {exc}") from exc
            return f"Watered! {item['name']} used."
        if self.repo.owns(item_id):
            raise FriendlyError("You already own that.")
        try:
            self.repo.spend(item["price"], f"Bought {item['name']}",
                            then=lambda c: self.repo.add_to_inventory(c, item_id))
        except InsufficientAcorns as exc:
            raise FriendlyError(f"Not enough acorns yet. {exc}") from exc
        self.equip(item_id, True)
        return f"{item['name']} bought and placed on your tree."

    def equip(self, item_id: str, on: bool) -> None:
        item = self.repo.get_item(item_id)
        if not item or not self.repo.owns(item_id):
            raise FriendlyError("Buy that item first.")
        slot = item["slot"]
        if not on and slot in EXCLUSIVE_SLOTS:
            # exclusive slots always keep something: fall back to the free starter
            starter = next(s for s in FREE_STARTERS if self.repo.get_item(s)["slot"] == slot)
            self.repo.set_equipped(starter, True, slot)
            return
        self.repo.set_equipped(item_id, on, slot if slot in EXCLUSIVE_SLOTS else None)

    def rebuild_balance_check(self) -> dict:
        """The ledger is the source of truth (ECO-11): the balance is its sum."""
        rows = self.repo.ledger(limit=1_000_000)
        return {"entries": len(rows), "balance": sum(r["delta"] for r in rows)}


def season_for(ts: float) -> str:
    """TREE-10: northern hemisphere seasons from the calendar."""
    m = dt.date.fromtimestamp(ts).month
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(m, "autumn")
