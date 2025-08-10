class Enemy:
    def __init__(self, name, AC, health, max_health, flafooted=False, **kw):
        self.name = name
        self.AC = AC
        self.health = health
        self.max_health = max_health
        self.flafooted = flafooted
        # New: probability distribution over possible current HPs after unresolved stochastic damage
        # Format: {hp_value: probability}. If None, use self.health deterministically.
        self.hp_distribution: dict[int, float] = None
        self.devise_strategem_used = False
        self.obrigatory_next_attack = None
        

    def current_AC(self):
        return self.AC

    def effective_hp_distribution(self):
        """Return {hp: prob} always."""
        if self.hp_distribution:
            return self.hp_distribution
        return {self.health: 1.0}

    def set_hp_distribution(self, dist: dict[int, float]):
        # Normalize (defensive)
        total = sum(dist.values())
        if total > 0:
            dist = {hp: p / total for hp, p in dist.items()}
        self.hp_distribution = dist

    def collapse_distribution_to_expected(self):
        """Optional helper: replace distribution with expected HP (rounded)."""
        if not self.hp_distribution:
            return
        exp_hp = round(sum(hp * p for hp, p in self.hp_distribution.items()))
        self.health = exp_hp
        self.hp_distribution = None

    def __hash__(self):
        return hash((
            self.name,
            self.AC,
            self.health,
            self.max_health,
            getattr(self, 'flafooted', None),
            getattr(self, 'is_investigated', None),
            getattr(self, 'ac_debuff', None)
        ))

    def to_hash(self):
        # Include distribution (sorted) for stable key
        base = {
            "name": self.name,
            "AC": self.AC,
            "health": self.health,
            "max_health": self.max_health,
            "flafooted": getattr(self, "flafooted", False),
            "is_investigated": getattr(self, "is_investigated", False),
            "ac_debuff": getattr(self, "ac_debuff", 0),
        }
        if self.hp_distribution:
            base["hp_dist"] = sorted(self.hp_distribution.items())
        return base

    @classmethod
    def from_hash(cls, h):
        name, AC, health, max_health, flafooted, is_investigated, ac_debuff = h
        return cls(name, AC, health, max_health, flafooted, is_investigated, ac_debuff)

