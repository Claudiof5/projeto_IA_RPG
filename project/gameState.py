from typing import TYPE_CHECKING
from copy import deepcopy
from enum import Enum

if TYPE_CHECKING:
    from player.player import Player
    from enemy import Enemy

def _sorted_hp_dist(hp_dist: dict[int, float] | None):
    if not hp_dist:
        return None
    # remove ~zero entries, renormalize
    cleaned = {hp: p for hp, p in hp_dist.items() if p > 0}
    total = sum(cleaned.values())
    if total:
        cleaned = {hp: p/total for hp, p in cleaned.items()}
    # collapse if deterministic
    if len(cleaned) == 1:
        (only_hp, only_p), = cleaned.items()
        if abs(only_p - 1.0) < 1e-9:
            return None  # let base health stand
    return tuple(sorted(cleaned.items()))

class GameState:
    def __init__(self, player_character, enemies, current_turn):
        self.player_character: Player = player_character
        self.enemies: list[Enemy] = enemies
        self.current_turn = current_turn


    def is_end_state(self):
        if self.player_character.health <= 0:
            return True
        if all(enemy.health <= 0 for enemy in self.enemies):
            return True
        return False
    
    def start_new_turn(self):
        self.current_turn += 1
        self.player_character.remaining_actions = self.player_character.actions_per_turn
        self.player_character.current_multiple_attack_penalty = 0
        for ability in self.player_character.abilities:
            ability.reset_per_turn_uses()
        for enemy in self.enemies:
            enemy.obrigatory_next_attack = None

        
    
    def __copy__(self):
        return deepcopy(self)

    def __eq__(self, other):
        if not isinstance(other, GameState):
            return False
        if self.current_turn != other.current_turn:
            return False
        if self.player_character != other.player_character:
            return False
        if len(self.enemies) != len(other.enemies):
            return False
        for e1, e2 in zip(self.enemies, other.enemies):
            if (e1.name != e2.name or
                e1.AC != e2.AC or
                e1.health != e2.health or
                getattr(e1, 'flafooted', None) != getattr(e2, 'flafooted', None) or
                getattr(e1, 'is_investigated', None) != getattr(e2, 'is_investigated', None) or
                getattr(e1, 'ac_debuff', None) != getattr(e2, 'ac_debuff', None)):
                return False
        return True
    
    def __hash__(self):
        return hash((
            self.current_turn,
            hash(self.player_character),
            tuple(hash(enemy) for enemy in self.enemies)
        ))

    def to_hash(self):
        return {
            "current_turn": self.current_turn,
            "player": self.player_character.to_hash(),
            "enemies": [e.to_hash() for e in self.enemies]
        }

    @classmethod
    def from_hash(cls, h):
        current_turn, player_hash, enemies_hash = h
        player = Player.from_hash(player_hash)
        enemies = [Enemy.from_hash(eh) for eh in enemies_hash]
        return cls(player, enemies, current_turn    )

    def canonical_key(self):
        """Return a stable JSON string representing the logical state.
        Ensures enums and hp distributions are serializable.
        """
        import json
        pc = self.player_character
        weapon = getattr(pc, 'current_weapon', None)

        def norm_hp_dist(dist):
            if not dist:
                return None
            cleaned = [(int(hp), float(p)) for hp, p in dist.items() if p > 0]
            if not cleaned:
                return None
            total = sum(p for _, p in cleaned)
            if total <= 0:
                return None
            cleaned = [(hp, p/total) for hp, p in cleaned]
            if len(cleaned) == 1 and abs(cleaned[0][1]-1.0) < 1e-12:
                return None
            cleaned.sort(key=lambda x: x[0])
            return cleaned

        enemies_ser = []
        for e in sorted(self.enemies, key=lambda x: x.name):
            enemies_ser.append({
                'name': e.name,
                'AC': e.AC,
                'health': e.health,
                'flafooted': getattr(e, 'flafooted', False),
                'ac_debuff': getattr(e, 'ac_debuff', 0),
                'hp_dist': norm_hp_dist(getattr(e, 'hp_distribution', None)),
            })

        abilities_ser = []
        for a in sorted(pc.abilities, key=lambda x: x.name):
            abilities_ser.append({
                'name': a.name,
                'uses': getattr(a, 'number_of_remaining_uses', None),
                'uses_turn': getattr(a, 'number_of_remaining_uses_per_turn', None),
            })

        def enum_name(v):
            if isinstance(v, Enum):
                return v.name
            return v

        weapon_state = enum_name(getattr(weapon, 'current_state', None)) if weapon else None

        key_obj = {
            'turn': self.current_turn,
            'player_hp': pc.health,
            'map_penalty': getattr(pc, 'current_multiple_attack_penalty', 0),
            'actions_left': getattr(pc, 'remaining_actions', 0),
            'weapon_state': weapon_state,
            'enemies': enemies_ser,
            'abilities': abilities_ser,
        }

        return json.dumps(key_obj, sort_keys=True, separators=(',', ':'))

