class Bonus:
    def __init__(self,attack_modifier=0, damage_modifier=0, critical_damage_modifier=0):
        self.attack_modifier = attack_modifier
        self.damage_modifier = damage_modifier
        self.critical_damage_modifier = critical_damage_modifier

    def __hash__(self):
        return hash((
            self.attack_modifier,
            self.damage_modifier,
            self.critical_damage_modifier
        ))
    def to_hash(self):
        def encode(x):
            return x.to_hash() if hasattr(x, "to_hash") else x
        return {
            "attack": encode(self.attack_modifier),
            "damage": encode(self.damage_modifier),
            "crit_damage": encode(self.critical_damage_modifier)
        }

    @classmethod
    def from_hash(cls, data):
        from dice_set import DiceSet
        def decode(x):
            return DiceSet.from_hash(x) if isinstance(x, dict) and "structure" in x else x
        return cls(
            attack_modifier=decode(data["attack"]),
            damage_modifier=decode(data["damage"]),
            critical_damage_modifier=decode(data["crit_damage"])
        )
