"""
Objective Functions Module
Defines fitness function for evaluating candidate solutions.
"""

import sys
import os
from typing import Dict, Tuple
from .design_space import CandidateSolution

# Add simulation_engine to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'simulation_engine'))

try:
    from simulator import HybridSystemSimulator
except ImportError:
    from simulation_engine.simulator import HybridSystemSimulator


class ObjectiveFunction:
    """Defines and evaluates fitness for candidate solutions using multi-objective optimization."""

    def __init__(
        self,
        load_file: str,
        weather_irradiance_file: str,
        budget: float,
        solar_weight: float = 0.30,
        grid_weight: float = 0.25,
        battery_weight: float = 0.15,
        efficiency_weight: float = 0.15,
        panel_penalty_weight: float = 0.15,
        roof_area_limit_m2: float = 100.0
    ):
        """
        Initialize objective function with multi-objective fitness.
        
        Args:
            load_file: Path to synthetic load CSV
            weather_irradiance_file: Path to weather/irradiance CSV
            budget: Budget constraint in ₹
            solar_weight: Weight for solar utilization (0-1)
            grid_weight: Weight for grid reduction (0-1)
            battery_weight: Weight for battery discharge support (0-1)
            efficiency_weight: Weight for component efficiency (0-1)
            panel_penalty_weight: Weight for penalizing excessive panel count (0-1)
            roof_area_limit_m2: Maximum roof area available in m²
        """
        self.load_file = load_file
        self.weather_irradiance_file = weather_irradiance_file
        self.budget = budget
        self.roof_area_limit_m2 = roof_area_limit_m2
        
        # Multi-objective weights
        self.solar_weight = solar_weight
        self.grid_weight = grid_weight
        self.battery_weight = battery_weight
        self.efficiency_weight = efficiency_weight
        self.panel_penalty_weight = panel_penalty_weight
        
        # Normalize weights to sum to 1.0
        total_weight = (solar_weight + grid_weight + battery_weight + 
                       efficiency_weight + panel_penalty_weight)
        self.solar_weight = solar_weight / total_weight
        self.grid_weight = grid_weight / total_weight
        self.battery_weight = battery_weight / total_weight
        self.efficiency_weight = efficiency_weight / total_weight
        self.panel_penalty_weight = panel_penalty_weight / total_weight

    def evaluate(self, candidate: CandidateSolution) -> Tuple[float, Dict]:
        """
        Evaluate fitness of a candidate solution using multi-objective optimization.
        
        Fitness = (solar_weight × solar_utilization) +
                  (grid_weight × grid_independence) +
                  (battery_weight × battery_support) +
                  (efficiency_weight × panel_efficiency_score) +
                  (panel_penalty_weight × (100 - panel_count_penalty))
        
        Constraints:
        - Budget: Reject if total_cost > budget
        - Roof Area: Heavily penalize if roof_area > limit
        
        Args:
            candidate: CandidateSolution to evaluate
            
        Returns:
            Tuple of (fitness_score, metrics_dict)
        """
        # ============ CONSTRAINT 1: BUDGET CHECK ============
        if candidate.total_cost > self.budget:
            return 0.0, {
                'grid_dependency': 100.0,
                'solar_utilization': 0.0,
                'estimated_savings': 0.0,
                'panel_efficiency_score': 0.0,
                'panel_count_penalty': 100.0,
                'roof_area_penalty': 0.0,
                'fitness': 0.0,
                'status': 'REJECTED - Over budget'
            }

        # ============ CONSTRAINT 2: ROOF AREA CHECK ============
        roof_area_penalty = 0.0
        if candidate.total_roof_area_m2 > self.roof_area_limit_m2:
            roof_area_excess = candidate.total_roof_area_m2 - self.roof_area_limit_m2
            roof_area_penalty_pct = min(100.0, (roof_area_excess / self.roof_area_limit_m2) * 100)
            roof_area_penalty = roof_area_penalty_pct
            # Don't reject, just heavily penalize
            if roof_area_penalty >= 100.0:
                return 0.0, {
                    'grid_dependency': 100.0,
                    'solar_utilization': 0.0,
                    'estimated_savings': 0.0,
                    'panel_efficiency_score': 0.0,
                    'panel_count_penalty': 0.0,
                    'roof_area_penalty': roof_area_penalty,
                    'fitness': 0.0,
                    'status': f'REJECTED - Roof area {candidate.total_roof_area_m2:.1f}m² exceeds limit'
                }

        try:
            # ============ RUN SIMULATION ============
            simulator = HybridSystemSimulator(
                load_file=self.load_file,
                solar_kw=candidate.solar_kw,
                battery_kwh=candidate.battery_kwh,
                battery_charge_kw=candidate.battery_kwh / 2,  # ~2hr charge time
                battery_discharge_kw=candidate.battery_kwh / 2,  # ~2hr discharge time
                weather_irradiance_csv=self.weather_irradiance_file
            )
            simulator.run()
            summary = simulator.summary()

            # Extract key metrics
            total_load = summary['Total Load']
            grid_used = summary['Grid Used']
            solar_used = summary['Solar Used']
            battery_discharge = summary['Battery Discharge']
            avg_soc = summary['Average SoC (%)']
            grid_dependency = summary['Grid Dependency (%)']

            # ============ OBJECTIVE 1: SOLAR UTILIZATION (Maximize) ============
            # Percentage of load met by solar energy
            if total_load > 0:
                solar_utilization = (solar_used / total_load) * 100
            else:
                solar_utilization = 0.0

            # ============ OBJECTIVE 2: GRID INDEPENDENCE (Maximize) ============
            # Convert grid dependency (minimize) to independence (maximize)
            grid_independence = 100 - grid_dependency

            # ============ OBJECTIVE 3: BATTERY SUPPORT (Maximize) ============
            # Percentage of load met by battery discharge
            if total_load > 0:
                battery_support = (battery_discharge / total_load) * 100
            else:
                battery_support = 0.0

            # ============ OBJECTIVE 4: PANEL EFFICIENCY REWARD (Maximize) ============
            # Reward higher efficiency panels; normalize to 0-100 scale
            # Typical solar panel efficiency range: 15-23%
            panel_efficiency_score = (candidate.panel_efficiency / 0.23) * 100
            panel_efficiency_score = min(100.0, max(0.0, panel_efficiency_score))

            # ============ OBJECTIVE 5: PANEL COUNT PENALTY (Minimize excess) ============
            # Penalize configurations with too many panels
            # Formula: penalty = (panel_count / optimal_panel_count) * 100
            # Optimal is ~15-20 panels for residential; penalize heavily above 25
            optimal_panel_count = 18.0
            panel_count_penalty = (candidate.solar_panels_count / optimal_panel_count) * 100
            panel_count_penalty = min(100.0, panel_count_penalty)
            # Convert penalty to score (higher is better)
            panel_count_score = 100.0 - panel_count_penalty

            # ============ INSTALLATION COMPLEXITY PENALTY ============
            # Penalize based on wiring and mounting complexity
            # Higher panel count and battery count increase complexity
            installation_complexity_factor = (candidate.solar_panels_count * 0.5 + 
                                             candidate.battery_units * 2.0)
            installation_complexity_penalty = min(20.0, installation_complexity_factor)
            installation_complexity_score = 100.0 - installation_complexity_penalty

            # ============ BATTERY HEALTH BONUS ============
            # Reward systems with battery in healthy SoC range (40-80%)
            battery_health_bonus = 0.0
            if 40 <= avg_soc <= 80:
                battery_health_bonus = 5.0
            elif 30 <= avg_soc <= 90:
                battery_health_bonus = 2.0

            # ============ CALCULATE ANNUAL SAVINGS ============
            grid_tariff = 8.0  # ₹/kWh (typical domestic rate)
            baseline_grid_cost = total_load * grid_tariff
            optimized_grid_cost = grid_used * grid_tariff
            estimated_savings = baseline_grid_cost - optimized_grid_cost

            # ============ MULTI-OBJECTIVE FITNESS CALCULATION ============
            # Weighted combination of all objectives (each normalized to 0-100)
            fitness_components = {
                'solar_util': solar_utilization,
                'grid_indep': grid_independence,
                'battery_sup': battery_support,
                'panel_eff': panel_efficiency_score,
                'panel_count': panel_count_score,
                'install_complexity': installation_complexity_score
            }

            fitness = (
                self.solar_weight * solar_utilization +
                self.grid_weight * grid_independence +
                self.battery_weight * battery_support +
                self.efficiency_weight * panel_efficiency_score +
                self.panel_penalty_weight * panel_count_score
            )

            # Apply penalties
            if roof_area_penalty > 0:
                roof_area_penalty_factor = (100.0 - roof_area_penalty) / 100.0
                fitness = fitness * roof_area_penalty_factor

            # Apply battery health bonus
            fitness += battery_health_bonus

            # Normalize to 0-100 scale
            fitness = max(0.0, min(fitness, 100.0))

            # ============ RETURN RESULTS ============
            metrics = {
                'grid_dependency': round(grid_dependency, 2),
                'solar_utilization': round(solar_utilization, 2),
                'battery_support': round(battery_support, 2),
                'grid_independence': round(grid_independence, 2),
                'panel_efficiency': round(candidate.panel_efficiency * 100, 2),  # as percentage
                'panel_efficiency_score': round(panel_efficiency_score, 2),
                'panel_count': candidate.solar_panels_count,
                'panel_count_penalty': round(panel_count_penalty, 2),
                'panel_count_score': round(panel_count_score, 2),
                'total_roof_area_m2': round(candidate.total_roof_area_m2, 2),
                'roof_area_penalty': round(roof_area_penalty, 2),
                'installation_complexity_score': round(installation_complexity_score, 2),
                'avg_soc': round(avg_soc, 2),
                'battery_health_bonus': round(battery_health_bonus, 2),
                'estimated_savings': round(estimated_savings, 2),
                'baseline_grid_cost': round(baseline_grid_cost, 2),
                'optimized_grid_cost': round(optimized_grid_cost, 2),
                'fitness': round(fitness, 2),
                'fitness_components': fitness_components,
                'status': 'VALID'
            }

            return fitness, metrics

        except Exception as e:
            return 0.0, {
                'grid_dependency': 100.0,
                'solar_utilization': 0.0,
                'estimated_savings': 0.0,
                'panel_efficiency_score': 0.0,
                'panel_count_penalty': 0.0,
                'roof_area_penalty': 0.0,
                'fitness': 0.0,
                'status': f'ERROR - {str(e)}'
            }

    def evaluate_batch(self, candidates: list) -> Dict:
        """
        Evaluate multiple candidates.
        
        Args:
            candidates: List of CandidateSolution objects
            
        Returns:
            Dictionary mapping candidate to (fitness, metrics)
        """
        results = {}
        
        print(f"\nEvaluating {len(candidates)} candidates...")
        for i, candidate in enumerate(candidates):
            fitness, metrics = self.evaluate(candidate)
            results[id(candidate)] = {
                'candidate': candidate,
                'fitness': fitness,
                'metrics': metrics
            }
            
            if (i + 1) % 10 == 0:
                print(f"  Progress: {i + 1}/{len(candidates)} evaluated")
        
        return results

    def print_evaluation_result(self, candidate: CandidateSolution, fitness: float, metrics: Dict):
        """Print evaluation result in formatted manner."""
        print("\n" + "-"*80)
        print(f"Solar: {candidate.solar_kw:.1f}kW ({candidate.solar_panels_count} panels) | "
              f"Battery: {candidate.battery_kwh:.1f}kWh | Cost: ₹{candidate.total_cost:,.0f}")
        print("-"*80)
        print(f"Status: {metrics['status']}")
        if metrics['status'] == 'VALID':
            print(f"Grid Dependency: {metrics['grid_dependency']:.1f}% | "
                  f"Grid Independence: {metrics['grid_independence']:.1f}%")
            print(f"Solar Utilization: {metrics['solar_utilization']:.1f}% | "
                  f"Battery Support: {metrics.get('battery_support', 0.0):.1f}%")
            print(f"Panel Efficiency: {metrics.get('panel_efficiency', 0.0):.2f}% | "
                  f"Roof Area: {metrics['total_roof_area_m2']:.1f}m²")
            print(f"Panel Count Penalty: {metrics.get('panel_count_penalty', 0.0):.1f}% | "
                  f"Installation Complexity Score: {metrics.get('installation_complexity_score', 0.0):.1f}")
            print(f"Avg Battery SoC: {metrics['avg_soc']:.1f}%")
            print(f"Estimated Annual Savings: ₹{metrics['estimated_savings'] * 12:,.0f}")
            print(f"\n🏆 Fitness Score: {fitness:.2f}/100")
        print("-"*80)
