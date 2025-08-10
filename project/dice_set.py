from itertools import product
from collections import Counter
import matplotlib.pyplot as plt
import numpy as np

class DiceSet:
    def __init__(self, dice_structure, shift_amount=0):
        """
        :param dice_structure: dict of the form {multiplier: {sides: count}}.
                               Example: {2: {6: 2}, 1: {8: 1}} => 2×2d6 + 1d8
        :param shift_amount: a flat bonus added to the total
        """
        self.dice_structure = dice_structure
        self.shift_amount = shift_amount
        # Normal distribution
        self._calculate_distribution(advantage=False)
        # Advantage distribution
        self._calculate_distribution(advantage=True)
        self._average()

    def __str__(self):
        retorno = ''
        count = 0
        for multiplier, dice_dict in self.dice_structure.items():
            if multiplier != 1:
                retorno += f'{multiplier}x('
            for key, value in dice_dict.items():
                if count == 0:
                    retorno += f"{value if value != 1 else ''}d{key}"
                else:
                    retorno += f" + {value if value != 1 else ''}d{key}"
                count += 1
            if multiplier != 1:
                retorno += ')'
        sum_str = f' + {self.shift_amount}' if self.shift_amount else ''
        return retorno + sum_str

    def __add__(self, other):
        if isinstance(other, (int, float)):
            # Add to shift amount
            return DiceSet(
                dice_structure=self._copy_structure(),
                shift_amount=self.shift_amount + other
            )
        elif isinstance(other, DiceSet):
            # Combine dice structures and shift amounts
            new_structure = self._merge_structures(other)
            return DiceSet(
                dice_structure=new_structure,
                shift_amount=self.shift_amount + other.shift_amount
            )
        else:
            return NotImplemented

    def __radd__(self, other):
        # Supports number + DiceSet
        return self.__add__(other)

    def __iadd__(self, other):
        if isinstance(other, (int, float)):
            self.shift_amount += other
        elif isinstance(other, DiceSet):
            self.shift_amount += other.shift_amount
            self._merge_into_self(other)
        else:
            return NotImplemented
        # Recalculate distributions after modification
        self._calculate_distribution(advantage=False)
        self._calculate_distribution(advantage=True)
        self._average()
        return self

    def __sub__(self, other):
        if isinstance(other, (int, float)):
            return DiceSet(
                dice_structure=self._copy_structure(),
                shift_amount=self.shift_amount - other
            )
        elif isinstance(other, DiceSet):
            new_structure = self._merge_structures(other, subtract=True)
            return DiceSet(
                dice_structure=new_structure,
                shift_amount=self.shift_amount - other.shift_amount
            )
        else:
            return NotImplemented

    def __rsub__(self, other):
        if isinstance(other, (int, float)):
            # For cases like 10 - dice, we invert the dice sum and subtract the shift.
            raise TypeError("Cannot subtract a DiceSet from a number.")
        return NotImplemented

    def __isub__(self, other):
        if isinstance(other, (int, float)):
            self.shift_amount -= other
        elif isinstance(other, DiceSet):
            self.shift_amount -= other.shift_amount
            self._merge_into_self(other, subtract=True)
        else:
            return NotImplemented
        # Recalculate distributions after modification
        self._calculate_distribution(advantage=False)
        self._calculate_distribution(advantage=True)
        self._average()
        return self

    def _copy_structure(self):
        return {mult: dice.copy() for mult, dice in self.dice_structure.items()}

    def _merge_structures(self, other, subtract=False):
        # Creates a new merged dice_structure
        new_structure = self._copy_structure()
        for mult, dice_dict in other.dice_structure.items():
            if mult not in new_structure:
                new_structure[mult] = {}
            for sides, count in dice_dict.items():
                current = new_structure[mult].get(sides, 0)
                new_count = current - count if subtract else current + count
                if new_count > 0:
                    new_structure[mult][sides] = new_count
                elif new_count <= 0 and sides in new_structure[mult]:
                    new_structure[mult].pop(sides)
            if not new_structure[mult]:
                new_structure.pop(mult)
        return new_structure

    def _merge_into_self(self, other, subtract=False):
        # Merges into self.dice_structure in-place
        for mult, dice_dict in other.dice_structure.items():
            if mult not in self.dice_structure:
                self.dice_structure[mult] = {}
            for sides, count in dice_dict.items():
                current = self.dice_structure[mult].get(sides, 0)
                new_count = current - count if subtract else current + count
                if new_count > 0:
                    self.dice_structure[mult][sides] = new_count
                elif new_count <= 0:
                    self.dice_structure[mult].pop(sides, None)
            if not self.dice_structure[mult]:
                self.dice_structure.pop(mult)

    def _calculate_distribution(self, advantage=False):
        all_ranges = []

        for multiplier, dice_dict in self.dice_structure.items():
            for sides, count in dice_dict.items():
                for _ in range(count):
                    all_ranges.append([multiplier * value for value in range(1, sides + 1)])

        all_rolls = product(*all_ranges)
        shifted_sums = [sum(roll) + self.shift_amount for roll in all_rolls]

        counter = Counter(shifted_sums)

        if advantage:
            adv_counter = Counter()
            for roll1, count1 in counter.items():
                for roll2, count2 in counter.items():
                    adv_counter[max(roll1, roll2)] += count1 * count2
            counter = adv_counter

        total_outcomes = sum(counter.values())
        sorted_sums = sorted(counter.items())

        cumulative = 0
        percentile_lookup = {}
        for roll_sum, count in sorted_sums:
            cumulative += count
            percentile_lookup[roll_sum] = cumulative / total_outcomes

        if advantage:
            self.counter_adv = counter
            self.total_outcomes_adv = total_outcomes
            self.sorted_sums_adv = sorted_sums
            self.percentile_lookup_adv = percentile_lookup
        else:
            self.counter = counter
            self.total_outcomes = total_outcomes
            self.sorted_sums = sorted_sums
            self.percentile_lookup = percentile_lookup

    def _average(self):
        
        self.average_advtg = sum(total * count for total, count in self.counter_adv.items()) / self.total_outcomes_adv
        
        self.average = sum(total * count for total, count in self.counter.items()) / self.total_outcomes

    def percentile_of(self, total, advantage=False):
        lookup = self.percentile_lookup_adv if advantage else self.percentile_lookup
        return 1 - lookup.get(total, 1.0)

    def plot_distribution(self, advantage=False):
        sorted_sums = self.sorted_sums_adv if advantage else self.sorted_sums
        total_outcomes = self.total_outcomes_adv if advantage else self.total_outcomes

        sums, counts = zip(*sorted_sums)
        percentages = [(count / total_outcomes) * 100 for count in counts]

        plt.figure(figsize=(10, 5))
        plt.bar(sums, percentages, width=0.8, align='center')
        plt.xlabel("Total Roll")
        plt.ylabel("Probability (%)")
        title_suffix = " (Advantage)" if advantage else ""
        plt.title(f"Dice Roll Distribution for {self}{title_suffix}")
        plt.grid(axis='y')
        plt.xticks(np.arange(min(sums), max(sums) + 1, 5))
        plt.show()
    

    def get_percentage_distribution(self, advantage=False):
        """
        Returns a dictionary {result: percentage} for the dice distribution.
        """
        sorted_sums = self.sorted_sums_adv if advantage else self.sorted_sums
        total_outcomes = self.total_outcomes_adv if advantage else self.total_outcomes

        return {result: (count / total_outcomes) for result, count in sorted_sums}
    
    def to_hash(self):
        return {
            "structure": self.dice_structure,
            "shift": self.shift_amount
        }

    @classmethod
    def from_hash(cls, data):
        return cls(data["structure"], data["shift"])

if __name__ == '__main__':
    dice = DiceSet({2: {6: 2}, 1: {8: 1}}, shift_amount=2)
    print(dice)
    print(dice + 1)
    print(dice - 1)
    dice.plot_distribution()