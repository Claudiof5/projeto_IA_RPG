from collections import defaultdict
from typing import List, Tuple, Dict
from bonus import Bonus
from gameState import GameState
from enemy import Enemy
from player.player import Player
from node_info import NodeInfo
import json, os
from player.ability import Ability

class ExpectimaxSolver:
    """
    Expectimax limited to the CURRENT turn only.
    Explores sequences of abilities whose total action cost
    <= remaining_actions (default 3). Max depth in actions = full turn.
    Returns top K (default 5) sequences (list of "Ability on Enemy") with expected damage.
    Persistent caching now MERGES entries (append/update) across solver instances using
    a canonical state key so identical logical states reached from different roots reuse work.
    """

    _CACHE_FILE = "expectimax_cache.json"
    _CACHE_VERSION = 1  # bump if serialization layout changes

    def __init__(self, top_k: int = 5, persist: bool = True):
        self.top_k = top_k
        self.persist = persist
        # Memo: (state_key, actions_left) -> (best_value, best_path_list_of_strings)
        self._memo: Dict[tuple, Tuple[float, List[str]]] = {}
        # Action availability cache: state_key -> list[(ability, enemy_idx)]
        self._action_cache: Dict[str, List[Tuple]] = {}
        # Node expansion cache: (state_key, ability_name, enemy_idx) -> NodeInfo
        self._nodeinfo_cache: Dict[tuple, NodeInfo] = {}
        if self.persist:
            self._load_cache()

    # ---------- Stable / Canonical serialization keys ----------

    def _canonicalize_state_hash(self, h):
        """Return a canonical representation of the state hash dict.
        Ensures ordering of enemies / abilities / hp distributions so that
        logically identical states map to identical JSON strings.
        """
        if not isinstance(h, dict):
            return h
        out = {}
        for k, v in sorted(h.items()):
            if k == "enemies" and isinstance(v, list):
                canon_enemies = []
                for e in v:
                    if not isinstance(e, dict):
                        canon_enemies.append(e)
                        continue
                    e_copy = {}
                    for ek, ev in sorted(e.items()):
                        if ek in ("hp_dist", "hp_distribution"):
                            # Expect list/tuple of pairs or None
                            if ev is None:
                                e_copy[ek] = None
                            else:
                                # Normalize: remove zero probs, sort
                                cleaned = [(hp, p) for hp, p in ev if p > 0]
                                cleaned.sort(key=lambda x: x[0])
                                e_copy[ek] = cleaned
                        else:
                            e_copy[ek] = ev
                    canon_enemies.append(e_copy)
                # sort enemies by name if present
                canon_enemies.sort(key=lambda d: d.get("name", ""))
                out[k] = canon_enemies
            elif k == "abilities" and isinstance(v, list):
                # Each ability entry assumed dict or tuple; sort by name if possible
                try:
                    out[k] = sorted(v, key=lambda a: (a.get("name") if isinstance(a, dict) else a[0]))
                except Exception:
                    out[k] = v
            else:
                out[k] = self._canonicalize_state_hash(v) if isinstance(v, dict) else v
        return out

    def _state_key(self, state: GameState) -> str:
        # Prefer a provided canonical_key method
        if hasattr(state, "canonical_key") and callable(getattr(state, "canonical_key")):
            return state.canonical_key()
        # Fall back to state.to_hash canonicalized
        try:
            raw = state.to_hash()
        except Exception:
            # Fallback last resort (not ideal for cross-instance reuse)
            return f"fallback:{id(state)}"
        canon = self._canonicalize_state_hash(raw)
        return json.dumps(canon, sort_keys=True, separators=(',', ':'))

    # ---------- Cached helpers ----------

    def _list_available_actions(self, state: GameState):
        sk = self._state_key(state)
        if sk in self._action_cache:
            return self._action_cache[sk]
        player = state.player_character
        weapon = player.current_weapon
        actions = []
        for idx, enemy in enumerate(state.enemies):
            if enemy.health <= 0:
                continue
            for ability in player._available_abilities_in_enemy(enemy, weapon):
                # Keep filtering of uses and costs inside ability.can_use_ability to allow reuse
                actions.append((ability, idx))
        self._action_cache[sk] = actions
        return actions

    def _expand(self, state: GameState, ability: Ability, enemy_idx: int) -> NodeInfo:
        key = (self._state_key(state), ability.name, enemy_idx)
        cached = self._nodeinfo_cache.get(key)
        if cached:
            return cached
        enemy = state.enemies[enemy_idx]
        node: NodeInfo = ability.use_ability(
            state.player_character.current_weapon,
            enemy,
            state,
            Bonus(),
        )
        self._nodeinfo_cache[key] = node
        return node

    # ---------- Core Expectimax ----------

    def _best_from_state(self, state: GameState, actions_left: int):
        """
        Returns:
            best_val (float),
            best_path (List[str]),
            rep_final_state (GameState)  # representative final state along chosen path
        """
        if actions_left <= 0 or state.is_end_state():
            return 0.0, [], state
        key = (self._state_key(state), actions_left)
        if key in self._memo:
            return self._memo[key]

        best_val = 0.0
        best_path: List[str] = []
        best_final_state: GameState = state
        actions = self._list_available_actions(state)
        if not actions:
            self._memo[key] = (0.0, [], state)
            return 0.0, [], state

        for ability, e_idx in actions:
            if ability.action_cost > actions_left:
                continue
            node = self._expand(state, ability, e_idx)
            success, ability_name, enemy_name, reward, next_states, cost = node
            if not success or cost > actions_left:
                continue

            future_exp = 0.0
            rep_path = []
            rep_final_state = None
            best_contrib = -1.0
            for nxt_state, prob in (next_states or {}).items():
                if prob <= 0:
                    continue
                v, p, final_st = self._best_from_state(nxt_state, actions_left - cost)
                contrib = prob * v
                future_exp += contrib
                if contrib > best_contrib:
                    best_contrib = contrib
                    rep_path = p
                    rep_final_state = final_st
            total = reward + future_exp
            if total > best_val:
                best_val = total
                best_path = [f"{ability_name} on {enemy_name}"] + rep_path
                best_final_state = rep_final_state or state

        self._memo[key] = (best_val, best_path, best_final_state)
        return best_val, best_path, best_final_state

    def _death_probabilities(self, state: GameState) -> Dict[str, float]:
        """
        Extract per-enemy probability of being dead (HP == 0) from hp_distribution if present.
        """
        probs = {}
        for e in state.enemies:
            if hasattr(e, "hp_distribution") and e.hp_distribution:
                probs[e.name] = e.hp_distribution.get(0, 0.0)
            else:
                probs[e.name] = 1.0 if e.health <= 0 else 0.0
        return probs

    def top_sequences(self, state: GameState):
        # Original interface preserved (returns score, path)
        enriched = self.top_sequences_with_death_probs(state)
        return [(score, path) for score, path, _death_probs in enriched]

    def top_sequences_with_death_probs(self, state: GameState):
        """
        Returns list of (expected_value, path, death_probabilities_dict)
        death_probabilities_dict: {enemy_name: P(dead after executing path)}
        """
        actions_left = state.player_character.remaining_actions
        actions = self._list_available_actions(state)
        results = []
        for ability, e_idx in actions:
            if ability.action_cost > actions_left:
                continue
            node = self._expand(state, ability, e_idx)
            success, ability_name, enemy_name, reward, next_states, cost = node
            if not success or cost > actions_left:
                continue
            future_exp = 0.0
            rep_path = []
            rep_final_state = None
            best_contrib = -1.0
            for nxt_state, prob in (next_states or {}).items():
                if prob <= 0:
                    continue
                v, p, final_st = self._best_from_state(nxt_state, actions_left - cost)
                contrib = prob * v
                future_exp += contrib
                if contrib > best_contrib:
                    best_contrib = contrib
                    rep_path = p
                    rep_final_state = final_st
            total = reward + future_exp
            final_state_for_branch = rep_final_state or state
            death_probs = self._death_probabilities(final_state_for_branch)
            results.append((total, [f"{ability_name} on {enemy_name}"] + rep_path, death_probs))
        results.sort(key=lambda x: x[0], reverse=True)
        top = results[: self.top_k]
        if self.persist:
            self._save_cache()
        return top

    def _enemy_hp_distributions(self, state: GameState):
        """
        Return {enemy_name: {hp: prob, ...}} (prob=1.0 if deterministic)
        """
        out = {}
        for e in state.enemies:
            if getattr(e, "hp_distribution", None):
                # copy & sort for readability
                out[e.name] = dict(sorted(e.hp_distribution.items()))
            else:
                out[e.name] = {e.health: 1.0}
        return out

    def top_sequences_with_distributions(self, state: GameState):
        """
        Returns list of:
            (expected_value, path, death_probabilities_dict, hp_distributions_dict)
        hp_distributions_dict: {enemy_name: {hp: prob}}
        """
        actions_left = state.player_character.remaining_actions
        actions = self._list_available_actions(state)
        results = []
        for ability, e_idx in actions:
            if ability.action_cost > actions_left:
                continue
            node = self._expand(state, ability, e_idx)
            success, ability_name, enemy_name, reward, next_states, cost = node
            if not success or cost > actions_left:
                continue

            future_exp = 0.0
            rep_path = []
            rep_final_state = None
            best_contrib = -1.0
            for nxt_state, prob in (next_states or {}).items():
                if prob <= 0:
                    continue
                v, p, final_st = self._best_from_state(nxt_state, actions_left - cost)
                contrib = prob * v
                future_exp += contrib
                if contrib > best_contrib:
                    best_contrib = contrib
                    rep_path = p
                    rep_final_state = final_st

            total = reward + future_exp
            final_state_for_branch = rep_final_state or state
            death_probs = self._death_probabilities(final_state_for_branch)
            hp_dists = self._enemy_hp_distributions(final_state_for_branch)
            results.append((
                total,
                [f"{ability_name} on {enemy_name}"] + rep_path,
                death_probs,
                hp_dists
            ))

        results.sort(key=lambda x: x[0], reverse=True)
        top = results[: self.top_k]
        if self.persist:
            self._save_cache()
        return top

    # ---------- Persistence (merge / append using stable keys) ----------

    def _save_cache(self):
        # Load existing cache to merge
        existing = {"version": self._CACHE_VERSION, "memo": {}, "nodeinfo": {}, "action_cache": {}}
        if os.path.exists(self._CACHE_FILE):
            try:
                with open(self._CACHE_FILE, "r") as f:
                    loaded = json.load(f)
                if loaded.get("version") == self._CACHE_VERSION:
                    existing.update({
                        "memo": loaded.get("memo", {}),
                        "nodeinfo": loaded.get("nodeinfo", {}),
                        "action_cache": loaded.get("action_cache", {})
                    })
            except Exception:
                pass  # ignore corrupt file

        # Merge memo
        for (state_key, actions_left), (val, path, *_rest) in self._memo.items():
            memo_key = f"{state_key}|{actions_left}"
            existing["memo"][memo_key] = {"best_value": val, "path": path}

        # Merge nodeinfo
        for (state_key, ability_name, enemy_idx), node in self._nodeinfo_cache.items():
            nk = f"{state_key}|{ability_name}|{enemy_idx}"
            node_val = node.to_hash()
            # Child states
            gs_dict = getattr(node, "dict_probability_of_gamestates", {}) or {}
            states_serialized = []
            for st, prob in gs_dict.items():
                try:
                    states_serialized.append({"prob": prob, "state": st.to_hash()})
                except Exception:
                    continue
            states_serialized.sort(key=lambda x: json.dumps(x["state"], sort_keys=True, separators=(',', ':')))
            existing["nodeinfo"][nk] = {"info": node_val, "next_states": states_serialized}

        # (Optional) merge action cache (only names, not required for correctness)
        for sk, acts in self._action_cache.items():
            if sk not in existing["action_cache"]:
                existing["action_cache"][sk] = [(a.name, idx) for a, idx in acts]

        existing["version"] = self._CACHE_VERSION

        try:
            with open(self._CACHE_FILE, "w") as f:
                json.dump(existing, f)
        except Exception as e:
            print(f"[ExpectimaxSolver] Cache save failed: {e}")

    def _load_cache(self):
        if not os.path.exists(self._CACHE_FILE):
            return
        try:
            with open(self._CACHE_FILE, "r") as f:
                data = json.load(f)
            if data.get("version") != self._CACHE_VERSION:
                return  # version mismatch - ignore
            # Rehydrate memo (cannot rebuild states, but value reuse works if keys repeat)
            for memo_key, payload in data.get("memo", {}).items():
                try:
                    state_key, actions_left = memo_key.rsplit("|", 1)
                    actions_left = int(actions_left)
                    self._memo[(state_key, actions_left)] = (payload["best_value"], payload["path"], None)
                except Exception:
                    continue
            # Rehydrate nodeinfo skeletons
            for nk, payload in data.get("nodeinfo", {}).items():
                try:
                    state_key, ability_name, enemy_idx = nk.rsplit("|", 2)
                    enemy_idx = int(enemy_idx)
                    # Lightweight NodeInfo reconstruction (full GameState children not rebuilt here)
                    self._nodeinfo_cache[(state_key, ability_name, enemy_idx)] = NodeInfo.from_hash(payload["info"]) if hasattr(NodeInfo, 'from_hash') else payload["info"]
                except Exception:
                    continue
        except Exception as e:
            print(f"[ExpectimaxSolver] Cache load failed: {e}")

    def save_cache(self):
        if self.persist:
            self._save_cache()