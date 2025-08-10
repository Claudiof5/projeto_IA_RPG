from copy import deepcopy
import numpy as np
from abc import ABC, abstractmethod
from bonus import Bonus
from enemy import Enemy
from weapon import Weapon, WeaponState
from typing import TYPE_CHECKING
from collections import defaultdict
from node_info import NodeInfo
from dataclasses import dataclass
from functools import lru_cache
import json

if TYPE_CHECKING:
    from gameState import GameState
    from dice_set import DiceSet



@dataclass
class AttackContext:
    attack_dice: 'DiceSet'
    dmg_dice: 'DiceSet'
    crit_dice: 'DiceSet'
    crit_chance: float
    hit_chance_total: float
    normal_hit_chance: float
    enemy_ac: int


class Ability(ABC):
    def __init__(self, name, action_cost=1,
                 attack_advantage=False, damage_advantage=False,
                 bonus: Bonus = Bonus(),
                 need_loaded_weapon=True, need_flatfooted_enemy=False, misfires_on_error=True, is_attack_ability=True,
                 max_uses_per_battle=np.inf,
                 max_uses_per_turn=np.inf):
        self.name = name
        self.action_cost = action_cost
        self.attack_advantage = attack_advantage
        self.damage_advantage = damage_advantage
        self.need_loaded_weapon = need_loaded_weapon
        self.need_flatfooted_enemy = need_flatfooted_enemy
        self.ability_bonus = bonus
        self.max_uses_per_battle = max_uses_per_battle
        self.number_of_remaining_uses = max_uses_per_battle
        self.max_uses_per_turn = max_uses_per_turn
        self.number_of_remaining_uses_per_turn = max_uses_per_turn
        self.misfires_on_error = misfires_on_error
        self.is_attack_ability = is_attack_ability
        self._reward_cache: dict = {}          # key -> reward
        self._kill_prob_cache: dict = {}       # key -> kill_probability
        self._expected_damage_cache: dict = {} # key -> expected_damage

    def reset_per_turn_uses(self):
        self.number_of_remaining_uses_per_turn = self.max_uses_per_turn

    def _compute_context(self, weapon: Weapon, enemy: Enemy, bonus: Bonus, gameState: 'GameState' = None) -> AttackContext:
        enemy_ac = enemy.current_AC()
        map_penalty = gameState.player_character.current_multiple_attack_penalty if gameState else 0

        attack_dice = (weapon.weapon_bonus.attack_modifier +
                       self.ability_bonus.attack_modifier +
                       bonus.attack_modifier +
                       map_penalty)

        dmg_dice: 'DiceSet' = (weapon.weapon_bonus.damage_modifier +
                               self.ability_bonus.damage_modifier +
                               bonus.damage_modifier)
        crit_dice: 'DiceSet' = (weapon.weapon_bonus.critical_damage_modifier +
                                self.ability_bonus.critical_damage_modifier +
                                bonus.critical_damage_modifier)

        crit_chance = attack_dice.percentile_of(enemy_ac + 10, advantage=self.attack_advantage)
        hit_chance_total = attack_dice.percentile_of(enemy_ac, advantage=self.attack_advantage)
        normal_hit_chance = max(hit_chance_total - crit_chance, 0)

        return AttackContext(
            attack_dice=attack_dice,
            dmg_dice=dmg_dice,
            crit_dice=crit_dice,
            crit_chance=crit_chance,
            hit_chance_total=hit_chance_total,
            normal_hit_chance=normal_hit_chance,
            enemy_ac=enemy_ac
        )

    # ---- Caching helpers ----
    def _context_cache_key(self, ctx: AttackContext, enemy_hp: int):
        """
        Hashable key for expected damage / kill probability.
        """
        def ds_key(ds):
            if hasattr(ds, "to_hash"):
                return json.dumps(ds.to_hash(), sort_keys=True, separators=(',', ':'))
            return hash(ds)
        return (
            ds_key(ctx.attack_dice),
            ds_key(ctx.dmg_dice),
            ds_key(ctx.crit_dice),
            ctx.enemy_ac,
            enemy_hp,
            self.attack_advantage,
            self.damage_advantage
        )

    def expected_damage(self, weapon: Weapon, enemy: Enemy, bonus: Bonus = Bonus(), gameState: 'GameState' = None):
        ctx = self._compute_context(weapon, enemy, bonus, gameState)
        k = self._context_cache_key(ctx, enemy_hp=-1)  # -1 => ignore HP for pure damage
        cached = self._expected_damage_cache.get(k)
        if cached is not None:
            return cached
        normal_damage = ctx.dmg_dice.average if not self.damage_advantage else ctx.dmg_dice.average_advtg
        critical_damage = ctx.crit_dice.average if not self.damage_advantage else ctx.crit_dice.average_advtg
        val = ctx.normal_hit_chance * normal_damage + ctx.crit_chance * critical_damage
        self._expected_damage_cache[k] = val
        return val

    def expected_damage_given_attack_roll(self, attack_roll, weapon: Weapon, enemy: Enemy, bonus: Bonus = Bonus()):
        enemyAC = enemy.current_AC()

        ability_damage_dice = weapon.weapon_bonus.damage_modifier + self.ability_bonus.damage_modifier + bonus.damage_modifier
        ability_critical_damage_dice = weapon.weapon_bonus.critical_damage_modifier + self.ability_bonus.critical_damage_modifier + bonus.critical_damage_modifier

        if attack_roll >= enemyAC + 10:
            return ability_critical_damage_dice.average if not self.damage_advantage else ability_critical_damage_dice.average_advtg
        if attack_roll > enemyAC:
            return ability_damage_dice.average if not self.damage_advantage else ability_damage_dice.average_advtg
        return 0
    
    def kill_probability(self, weapon: Weapon, enemy: Enemy, bonus: Bonus = Bonus(), gameState: 'GameState' = None) -> float:
        def kill_probability_from_distribution(dist: dict[int, float], hp: int) -> float:
            return sum(p for dmg, p in dist.items() if dmg >= hp)

        # Build context once
        ctx = self._compute_context(weapon, enemy, bonus, gameState)
        dmg_dist = ctx.dmg_dice.get_percentage_distribution(advantage=self.damage_advantage)
        crit_dist = ctx.crit_dice.get_percentage_distribution(advantage=self.damage_advantage)

        # If enemy has an unresolved HP distribution, mix thresholds
        hp_dist = getattr(enemy, "hp_distribution", None)
        if hp_dist:
            total = 0.0
            for hp_value, hp_prob in hp_dist.items():
                if hp_value <= 0:
                    total += hp_prob  # already dead
                    continue
                normal_kill = kill_probability_from_distribution(dmg_dist, hp_value)
                crit_kill = kill_probability_from_distribution(crit_dist, hp_value)
                total += hp_prob * (ctx.normal_hit_chance * normal_kill + ctx.crit_chance * crit_kill)
            return total

        # Deterministic HP
        enemy_hp = enemy.health
        if enemy_hp <= 0:
            return 1.0
        normal_kill = kill_probability_from_distribution(dmg_dist, enemy_hp)
        crit_kill = kill_probability_from_distribution(crit_dist, enemy_hp)
        return ctx.normal_hit_chance * normal_kill + ctx.crit_chance * crit_kill

    def next_state(self, weapon: Weapon, enemy: Enemy, gameState: 'GameState', bonus: Bonus = Bonus()):
        """
        Build successor states.
        If misfires_on_error:
            miss -> JAMMED weapon (no damage applied)
            hit  -> split into (kill state if hp=0 mass) and (alive distribution state) with probabilities scaled by hit chance
            (distribution stored in alive state is conditional on still alive)
        If not misfires_on_error:
            aggregate miss+hit, then if hp_probs[0] in (0,1) split into dead state + alive distribution state.
        """
        ctx = self._compute_context(weapon, enemy, bonus, gameState)

        normal_damage_distribution = ctx.dmg_dice.get_percentage_distribution()
        critical_damage_distribution = ctx.crit_dice.get_percentage_distribution()

        miss_chance = 1 - ctx.hit_chance_total

        # --- Misfire path (weapon jams on miss) ---
        if self.misfires_on_error:
            # Build conditional-on-hit HP distribution (exclude miss mass)
            if ctx.hit_chance_total > 0:
                hp_probs: dict[int, float] = defaultdict(float)
                base_hp = enemy.health
                # Normal hits
                for dmg, p in normal_damage_distribution.items():
                    new_hp = max(0, base_hp - dmg)
                    hp_probs[new_hp] += ctx.normal_hit_chance * p
                # Critical hits
                for dmg, p in critical_damage_distribution.items():
                    new_hp = max(0, base_hp - dmg)
                    hp_probs[new_hp] += ctx.crit_chance * p
                # Normalize to 1 (conditional on hit)
                total_hit_mass = sum(hp_probs.values())
                if total_hit_mass > 0:
                    for k2 in list(hp_probs.keys()):
                        hp_probs[k2] /= total_hit_mass
            else:
                # Cannot hit at all: only jam state
                jammed_state = gameState.__copy__()
                jammed_state.player_character.remaining_actions -= self.action_cost
                if self.is_attack_ability:
                    jammed_state.player_character.current_multiple_attack_penalty -= 5
                for ability in jammed_state.player_character.abilities:
                    if ability.name == self.name:
                        ability.number_of_remaining_uses -= 1
                        ability.number_of_remaining_uses_per_turn -= 1
                        break
                jammed_state.player_character.current_weapon.current_state = WeaponState.JAMMED
                return {jammed_state: 1.0}

            # Base hit state template
            base_hit_state = gameState.__copy__()
            base_hit_state.player_character.remaining_actions -= self.action_cost
            if self.is_attack_ability:
                base_hit_state.player_character.current_multiple_attack_penalty -= 5
            base_hit_state.player_character.current_weapon.current_state = WeaponState.UNLOADED
            for ability in base_hit_state.player_character.abilities:
                if ability.name == self.name:
                    ability.number_of_remaining_uses -= 1
                    ability.number_of_remaining_uses_per_turn -= 1
                    break

            p_dead_on_hit = hp_probs.get(0, 0.0)
            result_states = {}

            # Non-hit (jam) branch
            jammed_state = gameState.__copy__()
            jammed_state.player_character.remaining_actions -= self.action_cost
            if self.is_attack_ability:
                jammed_state.player_character.current_multiple_attack_penalty -= 5
            jammed_state.player_character.current_weapon.current_state = WeaponState.JAMMED
            for ability in jammed_state.player_character.abilities:
                if ability.name == self.name:
                    ability.number_of_remaining_uses -= 1
                    ability.number_of_remaining_uses_per_turn -= 1
                    break
            result_states[jammed_state] = miss_chance

            # Split hit branch if partial death probability
            if 0 < p_dead_on_hit < 1:
                # Dead state
                dead_state = base_hit_state.__copy__()
                for e2 in dead_state.enemies:
                    if e2.name == enemy.name:
                        e2.health = 0
                        e2.hp_distribution = None
                        break
                result_states[dead_state] = ctx.hit_chance_total * p_dead_on_hit

                # Alive distribution state (conditional on alive)
                alive_probs = {hp: p for hp, p in hp_probs.items() if hp != 0}
                alive_total = sum(alive_probs.values())
                if alive_total > 0:
                    for k2 in list(alive_probs.keys()):
                        alive_probs[k2] /= alive_total
                alive_state = base_hit_state.__copy__()
                for e2 in alive_state.enemies:
                    if e2.name == enemy.name:
                        e2.set_hp_distribution(alive_probs)
                        break
                result_states[alive_state] = ctx.hit_chance_total * (1 - p_dead_on_hit)
            else:
                # Single hit state (either always dead or never dead)
                hit_state = base_hit_state
                for e2 in hit_state.enemies:
                    if e2.name == enemy.name:
                        if p_dead_on_hit == 1.0:
                            e2.health = 0
                            e2.hp_distribution = None
                        else:
                            e2.set_hp_distribution(dict(hp_probs))
                        break
                result_states[hit_state] = ctx.hit_chance_total

            return result_states

        # --- Non-misfire path (single aggregated distribution before splitting) ---
        hp_probs: dict[int, float] = defaultdict(float)
        base_hp = enemy.health
        # Miss keeps base HP
        hp_probs[base_hp] += miss_chance
        # Normal hits
        for dmg, p in normal_damage_distribution.items():
            new_hp = max(0, base_hp - dmg)
            hp_probs[new_hp] += ctx.normal_hit_chance * p
        # Critical hits
        for dmg, p in critical_damage_distribution.items():
            new_hp = max(0, base_hp - dmg)
            hp_probs[new_hp] += ctx.crit_chance * p
        # Normalize distribution (should already sum ~1)
        total = sum(hp_probs.values())
        if total > 0:
            for k2 in list(hp_probs.keys()):
                hp_probs[k2] /= total

        p_dead = hp_probs.get(0, 0.0)
        result_states = {}

        # Common base state template for alive outcomes
        base_state = gameState.__copy__()
        base_state.player_character.remaining_actions -= self.action_cost
        if self.is_attack_ability:
            base_state.player_character.current_multiple_attack_penalty -= 5
        base_state.player_character.current_weapon.current_state = WeaponState.UNLOADED
        for ability in base_state.player_character.abilities:
            if ability.name == self.name:
                ability.number_of_remaining_uses -= 1
                ability.number_of_remaining_uses_per_turn -= 1
                break

        if 0 < p_dead < 1:
            # Dead state
            dead_state = base_state.__copy__()
            for e2 in dead_state.enemies:
                if e2.name == enemy.name:
                    e2.health = 0
                    e2.hp_distribution = None
                    break
            result_states[dead_state] = p_dead

            # Alive distribution state (conditional on alive)
            alive_probs = {hp: p for hp, p in hp_probs.items() if hp != 0}
            alive_total = sum(alive_probs.values())
            if alive_total > 0:
                for k2 in list(alive_probs.keys()):
                    alive_probs[k2] /= alive_total
            alive_state = base_state.__copy__()
            for e2 in alive_state.enemies:
                if e2.name == enemy.name:
                    e2.set_hp_distribution(alive_probs)
                    break
            result_states[alive_state] = 1 - p_dead
        else:
            # Single outcome (all dead OR none dead)
            single_state = base_state
            for e2 in single_state.enemies:
                if e2.name == enemy.name:
                    if p_dead == 1.0:
                        e2.health = 0
                        e2.hp_distribution = None
                    else:
                        e2.set_hp_distribution(dict(hp_probs))
                    break
            result_states[single_state] = 1.0

        return result_states

    def can_use_ability(self, weapon: Weapon, enemy: Enemy):
        weapon_needs_loading = self.need_loaded_weapon and weapon.current_state != WeaponState.LOADED
        needs_flatfooted_enemy = self.need_flatfooted_enemy and not enemy.flafooted
        is_weapon_jammed = weapon.current_state == WeaponState.JAMMED
        dont_have_remaining_uses = self.number_of_remaining_uses <= 0 or self.number_of_remaining_uses_per_turn <= 0

        if needs_flatfooted_enemy or weapon_needs_loading or dont_have_remaining_uses or is_weapon_jammed:
            return False
        return True


    def get_reward(self, weapon: Weapon, enemy: Enemy, bonus: Bonus = Bonus(), gameState: 'GameState' = None):
        return self.expected_damage(weapon, enemy, bonus, gameState) + self.kill_probability(weapon, enemy, bonus, gameState) * enemy.max_health
    
    def use_ability(self, weapon: Weapon, enemy: Enemy, gameState: 'GameState', bonus: Bonus = Bonus()):
        if not self.can_use_ability(weapon, enemy):
            return NodeInfo()
        
        
            
        reward = self.get_reward(weapon, enemy, bonus, gameState)
        next_states = self.next_state(weapon, enemy, gameState,  bonus)
        cost = self.action_cost
        return NodeInfo(
            is_node_available=True,
            action_used_to_reach_node=self.name,
            enemy_target=enemy.name,
            reward=reward,
            dict_probability_of_gamestates=next_states,
            action_cost=cost
        )

    def __eq__(self, other):
        if not isinstance(other, Ability):
            return False
        return (
            self.name == other.name and
            self.action_cost == other.action_cost and
            self.attack_advantage == other.attack_advantage and
            self.damage_advantage == other.damage_advantage and
            self.need_loaded_weapon == other.need_loaded_weapon and
            self.need_flatfooted_enemy == other.need_flatfooted_enemy and
            self.ability_bonus == other.ability_bonus and
            self.max_uses_per_battle == other.max_uses_per_battle and
            self.number_of_remaining_uses == other.number_of_remaining_uses and
            self.misfires_on_error == other.misfires_on_error and
            self.is_attack_ability == other.is_attack_ability
        )
    
    def __hash__(self):
        return super().__hash__()

    def to_hash(self):
        return {
            "name": self.name,
            "action_cost": self.action_cost,
            "attack_adv": self.attack_advantage,
            "damage_adv": self.damage_advantage,
            "need_loaded": self.need_loaded_weapon,
            "need_flatfooted": self.need_flatfooted_enemy,
            "misfires": self.misfires_on_error,
            "is_attack": self.is_attack_ability,
            "remaining": getattr(self, "number_of_remaining_uses", None),
            "bonus": self.ability_bonus.to_hash()
        }
    @classmethod
    def from_hash(cls, h):
        name, action_cost, attack_advantage, damage_advantage, need_loaded_weapon, need_flatfooted_enemy, ability_bonus, max_uses_per_battle, number_of_remaining_uses, misfires_on_error, is_attack_ability = h
        ability_bonus = Bonus.from_hash(ability_bonus)
        return cls(name, action_cost, attack_advantage, damage_advantage, ability_bonus,
                   need_loaded_weapon, need_flatfooted_enemy, misfires_on_error,
                   is_attack_ability=is_attack_ability,
                   max_uses_per_battle=max_uses_per_battle)


class NonTargetAbility(ABC):
    def __init__(self, name, action_cost=1, number_of_uses_per_turn=1, max_uses_per_battle=np.inf):
        self.name = name
        self.action_cost = action_cost
        self.max_uses_per_battle = max_uses_per_battle
        self.number_of_remaining_uses = max_uses_per_battle
        self.number_of_remaining_uses_per_turn = number_of_uses_per_turn
        self.is_attack_ability = False

    @abstractmethod
    def can_use_ability(self, weapon: Weapon, enemy: Enemy= None):
        pass
    
    @abstractmethod
    def next_state(self, weapon: Weapon, enemy: Enemy, bonus: Bonus = Bonus()):
        pass
    
    def get_action_cost(self, weapon: Weapon, enemy: Enemy = None):
        return self.action_cost
    
    def use_ability(self, weapon: Weapon, enemy: Enemy, gameState: 'GameState', bonus: Bonus = Bonus(), fixed_attack_roll=None):
        if not self.can_use_ability(weapon, enemy):
            return NodeInfo()
        next_states = self.next_state(weapon, enemy, gameState, bonus)
        cost = self.get_action_cost(weapon, enemy)

        return NodeInfo(
            is_node_available=True,
            action_used_to_reach_node=self.name,
            reward=0,
            dict_probability_of_gamestates=next_states,
            action_cost=cost
        )


    def __eq__(self, other):
        if not isinstance(other, Ability):
            return False
        return (
            self.name == other.name and
            self.action_cost == other.action_cost and
            self.max_uses_per_battle == other.max_uses_per_battle and
            self.is_attack_ability == other.is_attack_ability
        )
    
    def __hash__(self):
        return super().__hash__()

    def to_hash(self):
        return (
            self.name,
            self.action_cost,
            self.max_uses_per_battle,
            self.is_attack_ability
        )
    @classmethod
    def from_hash(cls, h):
        name, action_cost, max_uses_per_battle, is_attack_ability = h
        return cls(name, action_cost, max_uses_per_battle, is_attack_ability)