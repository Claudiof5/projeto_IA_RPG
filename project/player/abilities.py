import numpy as np
from dice_set import DiceSet
from bonus import Bonus
from weapon import Weapon, WeaponState
from enemy import Enemy

from player.ability import Ability, NonTargetAbility
from gameState import GameState
from node_info import NodeInfo
from copy import deepcopy
class Strike(Ability):
    def __init__(self):
        super().__init__('Strike')

class AccidentalShot(Ability):
    def __init__(self):
        super().__init__('Accidental Shot', action_cost=2,
                         attack_advantage=True, damage_advantage=True,
                         max_uses_per_battle=1)
        
class SnipersAim(Ability):
    def __init__(self):
        bonus = Bonus(attack_modifier=2)
        super().__init__('Sniper\'s Aim', action_cost=2, bonus=bonus)

class RiskyReload(Ability):
    def __init__(self):
        super().__init__('Risky Reload', need_loaded_weapon=False, misfires_on_error=True)

    def can_use_ability(self, weapon, enemy):
        if weapon.current_state == WeaponState.LOADED:
            return False
        return super().can_use_ability(weapon, enemy)

class VitalShot(Ability):
    def __init__(self):
        bonus = Bonus(damage_modifier=DiceSet({1:{6:3, 8:1}}), critical_damage_modifier=DiceSet({2:{6:3, 12:1}}))
        super().__init__('Vital Shot', action_cost=2, need_flatfooted_enemy=True, bonus=bonus)

class SkyIrisAbility(Ability):
    def __init__(self):
        super().__init__('SkyIrisAbility', action_cost=2,
                         attack_advantage=True, max_uses_per_battle=1)

class ArmaSkyIris(Weapon):
    def __init__(self):
        attack_dice = DiceSet({1:{20:1}}, 25)
        normal_damage_dice = DiceSet({1:{8:2, 4:1}}, 3)
        critical_damage_dice = DiceSet({2:{12:2, 4:1}, 1:{12:1}}, 6)
        super().__init__('Arma1', attack_dice, normal_damage_dice, critical_damage_dice,
                         abilities=[SkyIrisAbility()])

class ArmaFogo(Weapon):
    def __init__(self):
        attack_dice = DiceSet({1:{20:1}}, 23)
        normal_damage_dice = DiceSet({1:{8:2, 4:1, 6:1}}, 3)
        critical_damage_dice = DiceSet({2:{12:2, 4:1, 6:1}, 1:{12:1}}, 6)
        super().__init__('Arma1', attack_dice, normal_damage_dice, critical_damage_dice)

class DeviseStrategem(Ability):
    def __init__(self):
        super().__init__('Devise a Strategem', action_cost=1, is_attack_ability=False, max_uses_per_battle=1)

    def action_cost_for_enemy(self, enemy):
        return 0 if enemy.is_investigated else 1

    def use_ability(self, player, enemy, bonus):
        # Pre-roll the attack and store in player for future use
        strategem_roll = player.current_weapon.weapon_bonus.attack_dice.average  # Replace with actual roll if needed
        player.strategem_target = enemy
        player.strategem_roll = strategem_roll

        next_states = {player.current_weapon.current_state: 1}  # No state change
        return True, self.name, enemy.name, 0, next_states, self.action_cost_for_enemy(enemy)
    
    def reset_uses(self):
        self.number_of_remaining_uses = 1

class Reload_Unjam(NonTargetAbility):
    def __init__(self, ):
        super().__init__('Reload/Unjam', action_cost=1, number_of_uses_per_turn= np.inf, max_uses_per_battle=np.inf)

    def can_use_ability(self, weapon: Weapon, enemy: Enemy= None):
        return weapon.current_state != WeaponState.LOADED

    def next_state(self, weapon: Weapon, enemy: Enemy, gameState: 'GameState', bonus: Bonus = Bonus()):
        
        gamestate = gameState.__copy__()
        gamestate.player_character.remaining_actions -= self.action_cost
        if weapon.current_state == WeaponState.JAMMED:
            gamestate.player_character.current_weapon.current_state = WeaponState.UNLOADED
            return {gamestate: 1}
        elif weapon.current_state == WeaponState.UNLOADED:
            gamestate.player_character.current_weapon.current_state = WeaponState.LOADED
            return {gamestate: 1}
        else:
            return {gamestate: 1}


    