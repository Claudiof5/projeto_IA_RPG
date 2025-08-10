from player.abilities import *
from enemy import Enemy
class Player:
    def __init__(self, name, health):
        self.name = name
        self.abilities = [Strike(), AccidentalShot(), SnipersAim(), VitalShot(), RiskyReload(), 
                          Reload_Unjam()]
        self.current_weapon:Weapon = ArmaFogo()
        self.stashed_weapon = ArmaSkyIris()
        self.actions_per_turn = 3
        self.remaining_actions = 3
        self.health = health
        self.current_multiple_attack_penalty = 0

    def _available_abilities_in_enemy(self, enemy: Enemy, weapon: Weapon):
        if enemy.health <= 0:
            return []
        abilities = self.abilities + weapon.abilities
        return [
            ability for ability in abilities
            if ability.can_use_ability(weapon, enemy)
        ]
    
    def __eq__(self, other):
        if not isinstance(other, Player):
            return False
        return (
            self.name == other.name and
            self.health == other.health and
            self.actions_per_turn == other.actions_per_turn and
            self.remaining_actions == other.remaining_actions and
            self.current_weapon == other.current_weapon and
            self.stashed_weapon == other.stashed_weapon and
            [a.name for a in self.abilities] == [a.name for a in other.abilities]
        )

    def __hash__(self):
        return hash((
            self.name,
            self.health,
            self.actions_per_turn,
            self.remaining_actions,
            self.current_multiple_attack_penalty,
            hash(self.current_weapon),
            hash(self.stashed_weapon),
            tuple(hash(a) for a in self.abilities)
        ))

    def to_hash(self):
        return {
            "name": self.name,
            "health": self.health,
            "actions_per_turn": self.actions_per_turn,
            "remaining_actions": self.remaining_actions,
            "map": self.current_multiple_attack_penalty,
            "weapon": self.current_weapon.to_hash(),
            "abilities": [a.to_hash() for a in self.abilities]
        }

    @classmethod
    def from_hash(cls, h):
        name, health, actions_per_turn, remaining_actions, current_multiple_attack_penalty, weapon_hash, stashed_weapon_hash, abilities_hash = h
        from player.abilities import ArmaSkyIris, ArmaFogo, Strike, AccidentalShot, SnipersAim, VitalShot, RiskyReload, Reload_Unjam
        # You may need a mapping from hash to ability/weapon class
        current_weapon = ArmaSkyIris.from_hash(weapon_hash)
        stashed_weapon = ArmaFogo.from_hash(stashed_weapon_hash)
        abilities = [Strike.from_hash(ah) for ah in abilities_hash]  # Adjust for your abilities
        player = cls(name, health)
        player.actions_per_turn = actions_per_turn
        player.remaining_actions = remaining_actions
        player.current_multiple_attack_penalty = current_multiple_attack_penalty
        player.current_weapon = current_weapon
        player.stashed_weapon = stashed_weapon
        player.abilities = abilities
        return player