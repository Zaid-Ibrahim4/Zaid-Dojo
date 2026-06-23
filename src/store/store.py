from __future__ import annotations
import json
import os
import sys
from datetime import datetime, timezone

_STORE_DIR = os.path.dirname(os.path.abspath(__file__))   
if _STORE_DIR not in sys.path:
    sys.path.insert(0, _STORE_DIR)
import derive 

_REPO_ROOT = os.path.dirname(os.path.dirname(_STORE_DIR))  


DEFAULT_DATA_DIR = os.path.join(_REPO_ROOT, "data", "learners")
DEFAULT_SEED_PATH = os.path.join(_STORE_DIR, "seed_scenarios.json")

SCHEMA_VERSION = 1


def _now_iso() -> str:
    """Current UTC time as `2026-06-23T10:15:00Z` — matches the schema's style."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    """Current UTC date as `2026-06-23`."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _atomic_write_json(path: str, obj: dict) -> None:
    """Write JSON so a crash can never leave a half-written file.

    We write to a temp file first, then `os.replace` it onto the real name.
    `os.replace` is atomic on the same filesystem (Windows and POSIX both),
    so a reader sees either the old file or the new one — never a torn write.
    This safety is exactly why one-file-per-learner is nice: only THIS
    learner's file is ever at risk during a save.
    """
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


class Store:
    """Persistence for learners + read-only access to the scenario bank."""

    def __init__(self, data_dir: str = DEFAULT_DATA_DIR,
                 seed_path: str = DEFAULT_SEED_PATH):
        self.data_dir = data_dir
        self.seed_path = seed_path
        os.makedirs(self.data_dir, exist_ok=True)
        # Load the scenario bank once at startup; it's read-only at runtime.
        self._scenarios = self._load_scenarios()

    def _load_scenarios(self) -> list:
        with open(self.seed_path, encoding="utf-8") as f:
            return json.load(f)

    def scenarios(self) -> list:
        """All scenarios (a copy, so callers can't mutate the bank)."""
        return list(self._scenarios)

    def get_scenario(self, scenario_id: str):
        """Resolve a `scenario_id` to its full record, or None if unknown."""
        for s in self._scenarios:
            if s.get("scenario_id") == scenario_id:
                return s
        return None

    def scenarios_for_level(self, level: str) -> list:
        """Scenarios at a given difficulty tier — what the game master picks from
        once `resume.next_level` tells it where the learner should play next."""
        return [s for s in self._scenarios if s.get("level") == level]

    def _path_for(self, learner_id: str) -> str:
        return os.path.join(self.data_dir, f"{learner_id}.json")

    def exists(self, learner_id: str) -> bool:
        """Have we seen this learner before? (Just: does their file exist.)"""
        return os.path.exists(self._path_for(learner_id))

    def list_learners(self) -> list:
        """Every known learner_id, sorted. The directory listing is the index."""
        ids = [name[:-len(".json")]
               for name in os.listdir(self.data_dir)
               if name.endswith(".json")]
        return sorted(ids)

    def load(self, learner_id: str):
        """Read a profile off disk into a dict, or None if there's no such learner."""
        path = self._path_for(learner_id)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def save(self, profile: dict) -> dict:
        """Write a profile to its own file (atomically). Returns the profile."""
        _atomic_write_json(self._path_for(profile["learner_id"]), profile)
        return profile

    def create_learner(self, learner_id: str, name: str) -> dict:
        """Make a brand-new, empty profile and persist it.

        Note we don't hand-write the derived fields (skills/level/resume) — we
        build only the SOURCE fields and run them through `recompute_derived`,
        exactly like a real session would. So even a zero-session learner's
        derived fields are *computed*, never guessed. Same path, every time.
        """
        if self.exists(learner_id):
            raise ValueError(f"learner '{learner_id}' already exists")
        profile = {
            "schema_version": SCHEMA_VERSION,
            "learner_id": learner_id,
            "name": name,
            "created": _today(),
            "last_seen": _now_iso(),
            "history": [],
        }
        profile = derive.recompute_derived(profile)
        return self.save(profile)

    def get_or_create_learner(self, learner_id: str, name: str) -> dict:
        """Load a returning learner, or create them if new. The game master's
        'new vs returning' branch in one call."""
        return self.load(learner_id) or self.create_learner(learner_id, name)

    def record_session(self, learner_id: str, session: dict) -> dict:
        profile = self.load(learner_id)
        if profile is None:
            raise KeyError(
                f"no learner '{learner_id}'; call create_learner first")

        session = self._finalize_session(learner_id, profile, session)
        updated = {
            **profile,
            "last_seen": session["played_at"],     
            "history": [*profile.get("history", []), session],
        }
        updated = derive.recompute_derived(updated)
        return self.save(updated)

    def _finalize_session(self, learner_id: str, profile: dict,
                          session: dict) -> dict:
        scores = session.get("scores") or {}
        missing = [d for d in derive.DIMENSIONS if d not in scores]
        if missing:
            raise ValueError(f"session.scores missing dimensions: {missing}")
        next_n = len(profile.get("history", [])) + 1
        owned = {
            "session_id": session.get("session_id") or f"{learner_id}-s{next_n}",
            "learner_id": learner_id,                  
            "played_at": session.get("played_at") or _now_iso(),
        }
        rest = {k: v for k, v in session.items() if k not in owned}
        return {**owned, **rest}
