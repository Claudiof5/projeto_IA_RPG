from abc import ABC
from enum import Enum
from bonus import Bonus


from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from player.ability import Ability

    
class WeaponState(Enum):
    JAMMED = -1
    UNLOADED = 0
    LOADED = 1

class Weapon(ABC):
    def __init__(self, name, attack_dice, normal_damage_dice, critical_damage_dice, abilities=[]):
        self.name = name
        self.weapon_bonus = Bonus(attack_dice, normal_damage_dice, critical_damage_dice)
        self.current_state = WeaponState.LOADED
        self.abilities:list[Ability] = abilities

    def __eq__(self, other):
        if not isinstance(other, Weapon):
            return False
        return (
            self.name == other.name and
            self.weapon_bonus == other.weapon_bonus and
            self.current_state == other.current_state and
            self.abilities == other.abilities
        )
    
    def __hash__(self):
        return hash((
            self.name,
            self.weapon_bonus,
            self.current_state,
            tuple(self.abilities)
        ))
    def to_hash(self):
        return {
            "name": self.name,
            "state": self.current_state.name if hasattr(self.current_state, "name") else self.current_state,
            "bonus": self.weapon_bonus.to_hash(),
            "abilities": [a.name for a in getattr(self, "abilities", [])]
        }
    @classmethod
    def from_hash(cls, h):
        name, weapon_bonus, current_state, abilities = h
        weapon_bonus = Bonus.from_hash(weapon_bonus)
        current_state = WeaponState(current_state)
        abilities = [Ability.from_hash(a) for a in abilities]
        return cls(name, weapon_bonus, current_state, abilities)

