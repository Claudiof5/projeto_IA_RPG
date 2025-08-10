from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict
import json

if TYPE_CHECKING:
    from gameState import GameState

@dataclass
class NodeInfo:
    is_node_available: bool = False
    action_used_to_reach_node: str = None
    enemy_target: str = None
    reward: float = 0.0
    dict_probability_of_gamestates: Dict['GameState', float] = None   # {GameState: probability}
    action_cost: int = 0

    def __iter__(self):
        return iter((
            self.is_node_available,
            self.action_used_to_reach_node,
            self.enemy_target,
            self.reward,
            self.dict_probability_of_gamestates,
            self.action_cost
        ))

    def to_hash(self):
        """
        JSON-serializable, deterministic representation.
        """
        base = {
            "is_node_available": self.is_node_available,
            "action_used_to_reach_node": self.action_used_to_reach_node,
            "enemy_target": self.enemy_target,
            "reward": self.reward,
            "action_cost": self.action_cost,
        }

        if getattr(self, "dict_probability_of_gamestates", None):
            states_serialized = []
            for gs, prob in self.dict_probability_of_gamestates.items():
                try:
                    st_dict = gs.to_hash()
                except Exception:
                    # Skip non-serializable states defensively
                    continue
                states_serialized.append({
                    "prob": prob,
                    "state": st_dict
                })
            # Deterministic order via JSON string key
            states_serialized.sort(
                key=lambda x: json.dumps(x["state"], sort_keys=True, separators=(',', ':'))
            )
            base["next_states"] = states_serialized
        else:
            base["next_states"] = []

        return base

    @classmethod
    def from_hash(cls, data):
        from gameState import GameState
        prob_dict = None
        if data.get("states"):
            prob_dict = {}
            for entry in data["states"]:
                gs = GameState.from_hash(entry["state"])
                prob_dict[gs] = entry["prob"]
        return cls(
            is_node_available=data.get("available", False),
            action_used_to_reach_node=data.get("action"),
            enemy_target=data.get("enemy"),
            reward=data.get("reward", 0.0),
            dict_probability_of_gamestates=prob_dict,
            action_cost=data.get("cost", 0)
        )

    def __hash__(self):
        """
        Snapshot hash: action metadata + (state_hash, prob) pairs.
        Rounds floats to reduce noise.
        """
        if self.dict_probability_of_gamestates:
            pairs = tuple(sorted(
                (hash(gs), round(prob, 8))
                for gs, prob in self.dict_probability_of_gamestates.items()
            ))
        else:
            pairs = ()
        return hash((
            self.action_used_to_reach_node,
            self.enemy_target,
            round(self.reward, 8),
            self.action_cost,
            pairs
        ))