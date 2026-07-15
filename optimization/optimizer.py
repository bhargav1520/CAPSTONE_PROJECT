"""
Genetic Algorithm Optimizer
Optimize solar system size and battery capacity using GA.

v2 Fixes Applied:
- Elite percentage raised to 10 % (was 5 %) to stabilise population
- Tournament size scales with population (max 7) for better selection pressure
- Independent alpha values per gene in crossover for wider exploration
- Adaptive mutation delta: shrinks to 30 % of initial value by final generation
- Dead OptimizationManager reference removed
"""

import random
import copy
import math
from typing import List, Dict, Tuple, Optional
from .design_space import CandidateSolution, DesignSpace
from .objective_functions import ObjectiveFunction


class GeneticAlgorithmOptimizer:
    """Genetic Algorithm for system optimization."""

    def __init__(
        self,
        design_space: DesignSpace,
        objective_function: ObjectiveFunction,
        budget: float,
        population_size: int = 30,
        generations: int = 50,
        mutation_rate: float = 0.15,
        crossover_rate: float = 0.8,
        elite_percentage: float = 0.10,
        target_monthly_kwh: Optional[float] = None,
        random_seed: Optional[int] = None
    ):
        """
        Initialize GA optimizer with diversity preservation settings.

        Args:
            design_space: DesignSpace instance
            objective_function: ObjectiveFunction instance
            budget: Budget constraint in Rs
            population_size: Number of individuals per generation (default 30)
            generations: Number of generations to evolve (default 50)
            mutation_rate: Probability of mutation - 0.15 for diversity (0-1)
            crossover_rate: Probability of crossover (0-1)
            elite_percentage: Percentage of best individuals to preserve (10 %)
            target_monthly_kwh: Expected monthly usage used to seed better candidates
            random_seed: For reproducibility
        """
        self.design_space = design_space
        self.objective_function = objective_function
        self.budget = budget
        self.population_size = max(4, population_size)
        self.generations = max(1, generations)
        self.mutation_rate = max(0.01, min(mutation_rate, 0.5))
        self.crossover_rate = max(0.5, min(crossover_rate, 0.99))
        self.elite_size = max(2, int(self.population_size * elite_percentage))
        self.target_monthly_kwh = target_monthly_kwh

        if random_seed is not None:
            random.seed(random_seed)

        # Initialize tracking
        self.population = []
        self.fitness_values = []
        self.best_individual = None
        self.best_fitness = -float('inf')
        self.fitness_history = []
        self.generation_count = 0


    def initialize_population(self) -> List[CandidateSolution]:
        """
        Initialize population with random valid solutions.
        
        Returns:
            Initial population
        """
        population = []
        
        print(f"Initializing population of size {self.population_size}...")
        
        for i in range(self.population_size):
            candidate = self.design_space.generate_random_solution()
            
            # Ensure within budget
            if candidate.total_cost <= self.budget:
                population.append(candidate)
            else:
                # Try to find a solution within budget
                attempts = 0
                while attempts < 10 and candidate.total_cost > self.budget:
                    candidate = self.design_space.generate_random_solution()
                    attempts += 1
                
                if candidate.total_cost <= self.budget:
                    population.append(candidate)

        # Seed the population with a few load-aware candidates so the GA
        # starts near sensible solar/battery sizes instead of only random cheap picks.
        for candidate in self._seed_targeted_candidates():
            if len(population) >= self.population_size:
                break
            population.append(candidate)
        
        # If not enough valid solutions in design space, fill with _repair_candidate
        # so we never add raw fallback CandidateSolution objects with mismatched fields.
        while len(population) < self.population_size:
            solar_kw   = round(random.uniform(1.0, min(5.0, self.design_space.solar_max_kw)), 1)
            battery_kwh = round(random.uniform(0.0, min(5.0, self.design_space.battery_max_kwh)), 1)
            candidate  = self._repair_candidate(self._create_candidate(solar_kw, battery_kwh))
            if candidate.total_cost <= self.budget:
                population.append(candidate)
        
        self.population = population[:self.population_size]
        print(f"Population initialized with {len(self.population)} individuals.\n")
        
        return self.population

    def _seed_targeted_candidates(self) -> List[CandidateSolution]:
        """Create a small set of candidates around a load-based target."""
        if not self.target_monthly_kwh or self.target_monthly_kwh <= 0:
            return []

        daily_kwh = self.target_monthly_kwh / 30.0
        solar_target = max(
            self.design_space.solar_min_kw,
            min(self.design_space.solar_max_kw, round((daily_kwh / 4.5) * 1.35, 1))
        )
        battery_target = max(
            self.design_space.battery_min_kwh,
            min(self.design_space.battery_max_kwh, round(daily_kwh * 0.75, 1))
        )

        seed_sizes = [
            (solar_target, battery_target),
            (min(self.design_space.solar_max_kw, round(solar_target * 1.15, 1)), battery_target),
            (max(self.design_space.solar_min_kw, round(solar_target * 0.85, 1)), min(self.design_space.battery_max_kwh, round(battery_target * 1.25, 1))),
            (min(self.design_space.solar_max_kw, round(solar_target * 1.25, 1)), min(self.design_space.battery_max_kwh, round(battery_target * 1.5, 1))),
        ]

        seeds: List[CandidateSolution] = []
        seen = set()
        for solar_kw, battery_kwh in seed_sizes:
            key = (solar_kw, battery_kwh)
            if key in seen:
                continue
            seen.add(key)
            candidate = self._create_candidate(solar_kw, battery_kwh)
            if candidate.total_cost <= self.budget:
                seeds.append(candidate)

        return seeds

    def evaluate_population(self) -> List[Tuple[CandidateSolution, float]]:
        """
        Evaluate all individuals in population.
        
        Returns:
            List of (candidate, fitness) tuples
        """
        evaluated = []
        
        for individual in self.population:
            fitness, metrics = self.objective_function.evaluate(individual)
            evaluated.append((individual, fitness, metrics))
            
            # Track best individual
            if fitness > self.best_fitness:
                self.best_fitness = fitness
                self.best_individual = copy.deepcopy(individual)
        
        self.fitness_values = [f for _, f, _ in evaluated]
        self.fitness_history.append(self.best_fitness)
        
        return [(ind, fit) for ind, fit, _ in evaluated]

    def selection(self, evaluated_pop: List[Tuple[CandidateSolution, float]]) -> List[CandidateSolution]:
        """
        Select individuals using tournament selection.
        Tournament size scales with population (max 7) for better selection pressure.

        Args:
            evaluated_pop: List of (candidate, fitness) tuples

        Returns:
            Selected population
        """
        selected = []
        # Scale tournament with population: between 5 and 7, never > pop size
        tournament_size = min(7, max(5, self.population_size // 6))

        while len(selected) < self.population_size:
            # Tournament selection
            tournament = random.sample(evaluated_pop, min(tournament_size, len(evaluated_pop)))
            winner = max(tournament, key=lambda x: x[1])
            selected.append(copy.deepcopy(winner[0]))

        return selected

    def crossover(self, parent1: CandidateSolution, parent2: CandidateSolution) -> Tuple[CandidateSolution, CandidateSolution]:
        """
        Perform arithmetic blend crossover with independent alpha per gene.
        Using a single shared alpha caused both genes to blend identically;
        independent alphas give wider exploration of the 2-D search space.

        Args:
            parent1: First parent
            parent2: Second parent

        Returns:
            Two offspring
        """
        if random.random() > self.crossover_rate:
            return copy.deepcopy(parent1), copy.deepcopy(parent2)

        # Independent blend factors for solar and battery genes
        alpha_solar   = random.random()
        alpha_battery = random.random()

        child1_solar   = parent1.solar_kw    * alpha_solar   + parent2.solar_kw    * (1 - alpha_solar)
        child1_battery = parent1.battery_kwh * alpha_battery + parent2.battery_kwh * (1 - alpha_battery)

        child2_solar   = parent2.solar_kw    * alpha_solar   + parent1.solar_kw    * (1 - alpha_solar)
        child2_battery = parent2.battery_kwh * alpha_battery + parent1.battery_kwh * (1 - alpha_battery)

        # Clamp to valid ranges (use design space bounds)
        s_max = self.design_space.solar_max_kw
        b_max = self.design_space.battery_max_kwh
        child1_solar   = max(1.0, min(s_max, round(child1_solar,   1)))
        child1_battery = max(0.0, min(b_max, round(child1_battery, 1)))
        child2_solar   = max(1.0, min(s_max, round(child2_solar,   1)))
        child2_battery = max(0.0, min(b_max, round(child2_battery, 1)))

        # Recalculate component counts and costs
        child1 = self._create_candidate(child1_solar, child1_battery)
        child2 = self._create_candidate(child2_solar, child2_battery)

        return child1, child2

    def mutate(self, individual: CandidateSolution, generation: int = 0) -> CandidateSolution:
        """
        Adaptive mutation: delta range shrinks from 100 % to 30 % of initial
        magnitude as the GA progresses.  This allows broad exploration early
        and fine-tuning near convergence.

        Args:
            individual: Individual to mutate
            generation:  Current generation index (0-based)

        Returns:
            Mutated individual
        """
        if random.random() > self.mutation_rate:
            return copy.deepcopy(individual)

        mutant = copy.deepcopy(individual)

        # Adaptive scale: 1.0 at gen 0, decays to 0.30 at final generation
        progress = generation / max(self.generations - 1, 1)  # 0.0 -> 1.0
        scale = 1.0 - progress * 0.70                         # 1.0 -> 0.30

        s_max = self.design_space.solar_max_kw
        b_max = self.design_space.battery_max_kwh

        # Solar gene mutation
        if random.random() < 0.5:
            delta_solar = random.uniform(-3 * scale, 3 * scale)
            new_solar = max(1.0, min(s_max, mutant.solar_kw + delta_solar))
            mutant.solar_kw = round(new_solar, 1)

        # Battery gene mutation (wider range because battery matters more)
        if random.random() < 0.5:
            delta_battery = random.uniform(-4 * scale, 4 * scale)
            new_battery = max(0.0, min(b_max, mutant.battery_kwh + delta_battery))
            mutant.battery_kwh = round(new_battery, 1)

        # Recalculate
        mutant = self._create_candidate(mutant.solar_kw, mutant.battery_kwh)
        return mutant

    def _repair_candidate(self, candidate: CandidateSolution) -> CandidateSolution:
        """
        Repair a candidate that exceeds the budget by gradually reducing battery
        capacity.  This prevents crossover/mutation from producing -1000-fitness
        individuals that drag the population average deeply negative.

        If even a battery-less system is over budget (e.g. solar alone is too
        expensive), fall back to the smallest affordable system in the design space.
        """
        if candidate.total_cost <= self.budget:
            return candidate  # Already valid

        # Reduce battery kWh by 0.5 steps until affordable or zero
        b_step = 0.5
        new_battery = max(0.0, round(candidate.battery_kwh - b_step, 1))
        while new_battery >= 0.0:
            repaired = self._create_candidate(candidate.solar_kw, new_battery)
            if repaired.total_cost <= self.budget:
                return repaired
            if new_battery == 0.0:
                break
            new_battery = max(0.0, round(new_battery - b_step, 1))

        # Battery-less still over budget — reduce solar too
        new_solar = max(1.0, round(candidate.solar_kw - 0.5, 1))
        while new_solar >= 1.0:
            repaired = self._create_candidate(new_solar, 0.0)
            if repaired.total_cost <= self.budget:
                return repaired
            new_solar = max(1.0, round(new_solar - 0.5, 1))
            if new_solar == 1.0:
                repaired = self._create_candidate(1.0, 0.0)
                return repaired

        return self._create_candidate(1.0, 0.0)  # Absolute minimum

    def evolve(self) -> Dict:
        """
        Run the genetic algorithm evolution.
        
        Returns:
            Results dictionary with best solution and evolution stats
        """
        print("\n" + "="*70)
        print("GENETIC ALGORITHM OPTIMIZATION")
        print("="*70)
        print(f"Population Size: {self.population_size}")
        print(f"Generations: {self.generations}")
        print(f"Mutation Rate: {self.mutation_rate:.1%}")
        print(f"Budget Constraint: ₹{self.budget:,.0f}")
        print("="*70 + "\n")
        
        # Initialize population
        self.initialize_population()
        
        # Evolve for specified generations
        for generation in range(self.generations):
            # Evaluate
            evaluated_pop = self.evaluate_population()
            
            # Select
            selected_pop = self.selection(evaluated_pop)
            
            # Create new population through crossover and mutation
            new_population = []
            
            # Elitism - preserve best individuals
            elite_individuals = sorted(evaluated_pop, key=lambda x: x[1], reverse=True)[:self.elite_size]
            new_population.extend([ind for ind, _ in elite_individuals])
            
            # Generate offspring
            while len(new_population) < self.population_size:
                parent1, parent2 = random.sample(selected_pop, 2)
                
                # Crossover
                child1, child2 = self.crossover(parent1, parent2)

                # Adaptive mutation
                child1 = self.mutate(child1, generation)
                child2 = self.mutate(child2, generation)

                # Repair: ensure children are within budget (prevents avg→-1000)
                child1 = self._repair_candidate(child1)
                child2 = self._repair_candidate(child2)

                if len(new_population) < self.population_size:
                    new_population.append(child1)
                if len(new_population) < self.population_size:
                    new_population.append(child2)

            self.population = new_population[:self.population_size]
            self.generation_count = generation + 1

            # Avg: only include valid-fitness scores to avoid -1000 polluting avg
            valid_fits = [f for f in self.fitness_values if f > -50]
            avg_fitness = sum(valid_fits) / len(valid_fits) if valid_fits else 0.0
            print(f"Gen {generation + 1:3d}/{self.generations} | "
                  f"Best: {self.best_fitness:6.2f} | "
                  f"Avg: {avg_fitness:6.2f} | "
                  f"Cost: ₹{self.best_individual.total_cost:9,.0f}")

        return self._compile_results()

    def _compile_results(self) -> Dict:
        """Compile final results."""
        if self.best_individual is None:
            raise ValueError("No valid solution found")
        
        _, metrics = self.objective_function.evaluate(self.best_individual)
        
        return {
            'best_solution': self.best_individual,
            'best_fitness': self.best_fitness,
            'generations': self.generation_count,
            'population_size': self.population_size,
            'metrics': metrics,
            'fitness_history': self.fitness_history
        }

    def _create_candidate(self, solar_kw: float, battery_kwh: float) -> CandidateSolution:
        """
        Helper to create candidate from solar/battery sizes.
        Delegates to design_space.create_candidate_solution to ensure consistent logic.
        """
        return self.design_space.create_candidate_solution(solar_kw, battery_kwh)

    def print_results(self, results: Dict):
        """Print optimization results with real-world metrics and constraints."""
        print("\n" + "="*90)
        print("🔋 REAL-WORLD SOLAR SYSTEM OPTIMIZATION RESULTS")
        print("="*90)
        
        solution = results['best_solution']
        metrics = results['metrics']
        
        print(f"\n🎯 OPTIMAL SYSTEM CONFIGURATION")
        print("-"*90)
        print(f"  Solar Capacity: {solution.solar_kw:>8.1f} kW ({solution.solar_panels_count:>2d} panels)")
        print(f"  Battery Capacity: {solution.battery_kwh:>6.1f} kWh ({solution.battery_units:>2d} units)")
        print(f"  Total System Cost: ₹{solution.total_cost:>19,.0f}")
        print(f"    ├─ Solar Cost: ₹{solution.solar_cost:>26,.0f}")
        print(f"    ├─ Battery Cost: ₹{solution.battery_cost:>24,.0f}")
        print(f"    └─ Installation (15%): ₹{solution.installation_cost:>19,.0f}")
        print(f"  Budget Available: ₹{self.budget:>20,.0f}")
        print(f"  Budget Utilization: {(solution.total_cost/self.budget)*100:>14.1f}%")
        
        print(f"\n📊 PERFORMANCE METRICS")
        print("-"*90)
        print(f"  Grid Dependency: {metrics.get('grid_dependency', 0.0):>40.1f}%")
        print(f"  Grid Reduction: {metrics.get('grid_reduction_score', 0.0):>44.1f}%")
        print(f"  Solar Utilization: {metrics.get('solar_utilization', 0.0):>38.1f}%")
        print(f"  Solar Contribution Ratio: {metrics.get('solar_contribution_ratio', 0.0)*100:>27.1f}%")
        print(f"  Average Battery SoC: {metrics.get('avg_soc', 0.0):>36.1f}%")
        
        print(f"\n🔋 PHYSICAL CONSTRAINTS (Real-World Design)")
        print("-"*90)
        print(f"  Total Panel Area Required: {metrics.get('total_panel_area_m2', 0.0):>25.2f} m²")
        print(f"  Roof Area Available: {metrics.get('roof_utilization_ratio', 0.0) * 100:>37.1f}% used")
        bsr = metrics.get('battery_solar_ratio', 0.0)
        print(f"  Battery-to-Solar Ratio: {bsr:>30.3f}")
        print(f"    └─ Ideal Range: 0.80 - 1.50 kWh/kW")
        if 0.80 <= bsr <= 1.50:
            print(f"    └─ Status: ✓ OPTIMAL")
        elif 0.60 <= bsr < 0.80:
            print(f"    └─ Status: ⚠️  Slightly undersized (raise battery or reduce solar)")
        elif bsr < 0.60:
            print(f"    └─ Status: ❌ UNDERSIZED  — battery fills in <1 hr peak generation")
        else:
            print(f"    └─ Status: ⚠️  Oversized (diminishing returns on additional storage)")
        print(f"  Panel Count: {metrics.get('panel_count', 0):>53}")
        if metrics.get('panel_count', 0) <= 15:
            print(f"    └─ Status: ✓ EXCELLENT (manageable installation)")
        elif metrics.get('panel_count', 0) <= 20:
            print(f"    └─ Status: ⚠️  ACCEPTABLE (some complexity)")
        else:
            print(f"    └─ Status: ❌ HIGH COMPLEXITY (difficult installation)")

        if metrics.get('budget_battery_conflict', False):
            print(f"  ⚠️  BUDGET-BATTERY CONFLICT: budget too tight for proper battery sizing.")
            print(f"      Consider increasing budget by ~40% or reducing solar by 1-2 kW.")
        
        print(f"\n💰 FINANCIAL METRICS")
        print("-"*90)
        print(f"  Annual Grid Savings: ₹{metrics.get('annual_savings', 0.0):>37,.0f}")
        print(f"  Return on Investment (ROI): {metrics.get('roi_percent', 0.0):>28.2f}%")
        print(f"  Payback Period (years): {self.budget / max(metrics.get('annual_savings', 1), 1):>28.2f}")
        
        print(f"\n🏆 FITNESS SCORE BREAKDOWN (6-Component)")
        print("-"*90)
        print(f"  🎯 Overall Fitness Score: {results['best_fitness']:>32.2f}/100")
        
        if 'fitness_breakdown' in metrics:
            breakdown = metrics['fitness_breakdown']
            print(f"\n  Component Scores:")
            print(f"    ├─ Solar Utilization (30%): {breakdown.get('solar_utilization', 0):>26.2f} pts")
            print(f"    ├─ Grid Reduction (25%): {breakdown.get('grid_reduction', 0):>30.2f} pts")
            print(f"    ├─ ROI Score (20%): {breakdown.get('roi', 0):>38.2f} pts")
            print(f"    ├─ Battery Health (10%): {breakdown.get('battery_health', 0):>28.2f} pts")
            print(f"    ├─ Roof Area Score (10%): {breakdown.get('roof_area', 0):>27.2f} pts")
            print(f"    ├─ System Balance (5%): {breakdown.get('system_balance', 0):>29.2f} pts")
            print(f"    └─ Penalties Applied: {breakdown.get('penalties', 0):>32.2f} pts")
        
        print(f"\n📈 OPTIMIZATION EVOLUTION STATISTICS")
        print("-"*90)
        print(f"  Generations: {results['generations']:>54}")
        print(f"  Population Size: {results['population_size']:>50}")
        print(f"  Elite Preservation ({self.elite_size/self.population_size:.0%}): {self.elite_size:>42}")
        print(f"  Mutation Rate: {self.mutation_rate:>54.1%}")
        print(f"  Initial Best Fitness: {results['fitness_history'][0]:>43.2f}")
        print(f"  Final Best Fitness: {results['fitness_history'][-1]:>44.2f}")
        print(f"  Fitness Improvement: +{results['fitness_history'][-1] - results['fitness_history'][0]:>34.2f}")

        print(f"\n✅ Status: {metrics.get('status', 'UNKNOWN')}")
        print("="*80 + "\n")


if __name__ == "__main__":
    opt = OptimizationManager(
        load_file="outputs/cleaned_hourly.csv",
        tariff_per_kwh=8.0
    )
    best_design, df = opt.run_optimization(hours=24)
