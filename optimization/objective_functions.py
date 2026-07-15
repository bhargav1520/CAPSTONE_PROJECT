"""
Objective Functions Module
Defines fitness function for evaluating candidate solutions.

v2 Fixes Applied:
- Battery minimum ratio raised from 0.30 to 1.0 kWh/kW (India industry standard)
- Grid tariff uses tiered slab pricing (consistent with main.py) instead of flat Rs 8
- ROI normalised against 20 % India benchmark (not 100 %)
- System balance ideal range updated to 0.80-1.50 kWh/kW (residential India)
- Budget-battery feasibility warning added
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


# ---------------------------------------------------------------------------
# Tiered domestic electricity slabs (India, Rs/kWh)
# Used consistently for both bill calculation and savings estimation
# ---------------------------------------------------------------------------
_DOMESTIC_SLABS = [
    (0,    50,   3.0),
    (50,   100,  4.5),
    (100,  200,  6.0),
    (200,  500,  8.0),
    (500,  float('inf'), 12.0),
]


def _effective_tariff(monthly_kwh: float) -> float:
    """Return weighted average tariff (Rs/kWh) using Indian domestic slab pricing."""
    if monthly_kwh <= 0:
        return 6.0
    total_cost, remaining = 0.0, monthly_kwh
    for lo, hi, rate in _DOMESTIC_SLABS:
        if remaining <= 0:
            break
        in_slab = min(remaining, hi - lo)
        total_cost += in_slab * rate
        remaining  -= in_slab
    return total_cost / monthly_kwh


class ObjectiveFunction:
    """
    Defines and evaluates fitness for candidate solutions with real-world solar constraints.

    Fitness Function (6-component weighted, sums to 100):
      30 % Solar Utilization  – fraction of load met directly by solar
      25 % Grid Reduction     – grid independence (100 - grid_dependency %)
      20 % ROI Score          – normalised vs 20 % India benchmark
      10 % Battery Health     – avg SoC in healthy 30-80 % range
      10 % Roof Area Score    – utilisation near 60 % target
       5 % System Balance     – battery-to-solar ratio in 0.80-1.50 range

    Hard Constraints (return -1000 fitness):
      1. Total system cost must not exceed budget
      2. Panel area must fit within available roof

    Soft Penalties (subtracted from fitness):
      Battery < 1.0 kWh/kW solar  : -40 pts  (undersized for India climate)
      Battery > 3.0 kWh/kW solar  : -20 pts  (grossly oversized)
      Panel count > 20            : -15 pts
      Panel count > 15            :  -5 pts
    """

    def __init__(
        self,
        load_file: str,
        weather_irradiance_file: str,
        budget: float,
        available_roof_area_m2: float = 50.0,
        solar_utilization_weight: float = 0.30,
        grid_reduction_weight: float = 0.25,
        roi_weight: float = 0.20,
        battery_health_weight: float = 0.10,
        roof_area_weight: float = 0.10,
        system_balance_weight: float = 0.05,
        max_panel_efficiency: float = 0.23,
        average_peak_sun_hours: float = 4.5
    ):
        """
        Initialize objective function with real-world solar design constraints.
        
        Args:
            load_file: Path to synthetic load CSV
            weather_irradiance_file: Path to weather/irradiance CSV
            budget: Budget constraint in ₹
            available_roof_area_m2: Available roof area for panels (m²)
            solar_utilization_weight: Weight for solar utilization (30%)
            grid_reduction_weight: Weight for grid reduction (25%)
            roi_weight: Weight for ROI (20%)
            battery_health_weight: Weight for battery health (10%)
            roof_area_weight: Weight for roof area efficiency (10%)
            system_balance_weight: Weight for battery-to-solar ratio (5%)
            max_panel_efficiency: Maximum panel efficiency for normalization
            average_peak_sun_hours: Average peak sun hours per day
        """
        self.load_file = load_file
        self.weather_irradiance_file = weather_irradiance_file
        self.budget = budget
        self.available_roof_area_m2 = available_roof_area_m2
        self.max_panel_efficiency = max_panel_efficiency
        self.average_peak_sun_hours = average_peak_sun_hours
        self.debug_metrics = os.getenv("IEMS_DEBUG", "0") == "1"
        
        # Weights for new fitness formula (sum to 1.0)
        self.solar_utilization_weight = solar_utilization_weight  # 0.30
        self.grid_reduction_weight = grid_reduction_weight  # 0.25
        self.roi_weight = roi_weight  # 0.20
        self.battery_health_weight = battery_health_weight  # 0.10
        self.roof_area_weight = roof_area_weight  # 0.10
        self.system_balance_weight = system_balance_weight  # 0.05

    def evaluate(self, candidate: CandidateSolution) -> Tuple[float, Dict]:
        """
        Evaluate fitness with real-world solar design constraints.
        
        New 6-Component Fitness Function:
        fitness = 0.30*SolarUtilization + 0.25*GridReduction + 0.20*ROI +
                  0.10*BatteryHealth + 0.10*RoofAreaScore + 0.05*SystemBalance

        Hard Constraints:
        1. Panel area must fit within available roof (if exceeded: -1000)
        2. Battery >= 100% of solar kW (1 kWh/kW minimum — India standard)
        3. Budget constraint (if exceeded: REJECT)

        Soft Penalties:
        - Panel count > 15: -5 fitness points
        - Panel count > 20: -15 fitness points
        
        Args:
            candidate: CandidateSolution to evaluate
            
        Returns:
            Tuple of (fitness_score, metrics_dict)
        """
        
        # ============ HARD CONSTRAINT 1: BUDGET CHECK ============
        if candidate.total_cost > self.budget:
            return -1000.0, {
                'grid_dependency': 100.0,
                'solar_utilization': 0.0,
                'roi': 0.0,
                'status': 'REJECTED - Over budget',
                'total_cost': round(candidate.total_cost, 2),
                'budget': round(self.budget, 2)
            }
        
        # ============ HARD CONSTRAINT 2: ROOF AREA CHECK ============
        # Panel area must fit within available roof
        if candidate.total_panel_area_m2 > self.available_roof_area_m2:
            area_excess = candidate.total_panel_area_m2 - self.available_roof_area_m2
            return -1000.0, {
                'grid_dependency': 100.0,
                'solar_utilization': 0.0,
                'roi': 0.0,
                'status': 'REJECTED - Panel area exceeds roof',
                'panel_area_required': round(candidate.total_panel_area_m2, 2),
                'roof_area_available': round(self.available_roof_area_m2, 2),
                'area_excess': round(area_excess, 2)
            }
        
        # ============ HARD CONSTRAINT 3: BATTERY-TO-SOLAR RATIO (>= 30%) ============
        battery_solar_ratio = candidate.battery_solar_ratio
        battery_ratio_penalty = 0.0

        # ── Battery sizing check (India standard: 1-3 kWh per kW solar) ──────
        if battery_solar_ratio < 1.0:
            # Undersized: fills in < 1 hr peak generation, wastes excess solar
            battery_ratio_penalty = 40.0
        elif battery_solar_ratio > 3.0:
            # Grossly oversized: battery rarely cycles, high capex waste
            battery_ratio_penalty = 20.0

        # ── Budget vs battery feasibility warning (informational) ─────────────
        remaining_for_battery = (
            self.budget - candidate.solar_cost - candidate.installation_cost
        )
        min_good_battery_cost = candidate.solar_kw * 1.0 * 60_000  # 1 kWh/kW @ Rs60k/kWh
        self._budget_battery_warning = (
            remaining_for_battery < min_good_battery_cost
            and candidate.solar_kw > 0
        )
        
        try:
            # ============ RUN SIMULATION ============
            simulator = HybridSystemSimulator(
                load_file=self.load_file,
                solar_kw=candidate.solar_kw,
                battery_kwh=candidate.battery_kwh,
                battery_charge_kw=candidate.battery_kwh / 2,
                battery_discharge_kw=candidate.battery_kwh / 2,
                weather_irradiance_csv=self.weather_irradiance_file
            )
            simulator.run()
            summary = simulator.summary()

            if self.debug_metrics:
                print(f"Solar Generated = {summary.get('Solar Available', 0.0):.2f} kWh")
                print(f"Load = {summary.get('Total Load', 0.0):.2f} kWh")
                print(f"Solar Used Directly = {summary.get('Solar Used', 0.0):.2f} kWh")
                print(f"Battery Charged = {summary.get('Battery Charged', 0.0):.2f} kWh")
                print(f"Battery Discharged = {summary.get('Battery Discharge', 0.0):.2f} kWh")
            
            # Extract metrics
            total_load = summary['Total Load']
            total_solar_available = summary.get('Solar Available', 0.0)
            grid_used = summary['Grid Used']
            solar_used = summary['Solar Used']
            battery_charged = summary.get('Battery Charged', 0.0)
            battery_discharge = summary['Battery Discharge']
            avg_soc = summary['Average SoC (%)']
            grid_dependency = summary['Grid Dependency (%)']
            
            # ============ COMPONENT 1: SOLAR UTILIZATION (30%) ============
            if total_load > 0:
                solar_utilization = (solar_used / total_load) * 100
                solar_contribution_ratio = solar_used / total_load
            else:
                solar_utilization = 0.0
                solar_contribution_ratio = 0.0
            
            # Normalize to 0-100
            solar_util_score = min(100.0, max(0.0, solar_utilization))
            
            # ============ COMPONENT 2: GRID REDUCTION (25%) ============
            # Maximize grid independence
            grid_reduction = 100.0 - grid_dependency
            grid_reduction_score = min(100.0, max(0.0, grid_reduction))
            
            # ============ COMPONENT 3: ROI - Return on Investment (20%) ============
            # Use tiered slab tariff (consistent with main.py bill calculation)
            # so that savings reflect actual rupee cost avoided – not a flat rate.
            grid_tariff = _effective_tariff(total_load)   # Rs/kWh – slab-weighted
            baseline_grid_cost_monthly  = total_load * grid_tariff
            optimized_grid_cost_monthly = grid_used  * grid_tariff
            monthly_savings = baseline_grid_cost_monthly - optimized_grid_cost_monthly
            annual_savings  = monthly_savings * 12

            if candidate.total_cost > 0:
                roi_percent = (annual_savings / candidate.total_cost) * 100
            else:
                roi_percent = 0.0

            # Normalise against India residential benchmark of 20 % p.a.
            # A 20 % ROI scores 100; 0 % ROI scores 0; beyond 20 % is capped.
            roi_score = min(100.0, max(0.0, (roi_percent / 20.0) * 100))
            
            # ============ COMPONENT 4: BATTERY HEALTH (10%) ============
            # Measure based on average SoC (healthy range: 30-80%)
            # Maximum health when SoC is between 30-80%
            if avg_soc < 30:
                # Battery too discharged - not ideal
                battery_health_score = (avg_soc / 30) * 50
            elif avg_soc <= 80:
                # Optimal range
                battery_health_score = 100.0
            else:
                # Battery too charged - not ideal
                battery_health_score = 100.0 - (avg_soc - 80) / 20 * 50
            
            battery_health_score = min(100.0, max(0.0, battery_health_score))
            
            # ============ COMPONENT 5: ROOF AREA SCORE (10%) ============
            # Prefer practical roof utilization instead of rewarding undersized systems.
            # Target a middle band so small systems do not win purely by leaving roof empty.
            roof_utilization_ratio = candidate.total_panel_area_m2 / self.available_roof_area_m2
            target_utilization = 0.60
            utilization_tolerance = 0.40
            roof_area_score = 100.0 - (abs(roof_utilization_ratio - target_utilization) / utilization_tolerance) * 100.0
            roof_area_score = min(100.0, max(0.0, roof_area_score))
            
            # ============ COMPONENT 6: SYSTEM BALANCE (5%) ============
            # India residential: 1.0-1.5 kWh storage per kW solar is the
            # sweet spot – covers evening peak after 6 hrs daylight generation.
            ideal_ratio_low  = 0.80   # min 0.8 kWh/kW
            ideal_ratio_high = 1.50   # max 1.5 kWh/kW (above = expensive overkill)

            if battery_solar_ratio < ideal_ratio_low:
                # Under-stored: straight-line penalty down to 0
                system_balance = (battery_solar_ratio / ideal_ratio_low) * 60
            elif battery_solar_ratio <= ideal_ratio_high:
                # Perfect range – full score
                system_balance = 100.0
            elif battery_solar_ratio <= 3.0:
                # Moderately oversized – gentle penalty
                system_balance = 100.0 - (
                    (battery_solar_ratio - ideal_ratio_high) / (3.0 - ideal_ratio_high)
                ) * 60
            else:
                # Severely oversized – rarely economical
                system_balance = 10.0

            system_balance_score = min(100.0, max(0.0, system_balance))
            
            # ============ SOFT PENALTIES ============
            panel_count_penalty = 0.0
            if candidate.solar_panels_count > 20:
                panel_count_penalty = 15.0
            elif candidate.solar_panels_count > 15:
                panel_count_penalty = 5.0
            
            # ============ CALCULATE FINAL FITNESS (6-component) ============
            fitness = (
                self.solar_utilization_weight * solar_util_score +      # 0.30
                self.grid_reduction_weight * grid_reduction_score +     # 0.25
                self.roi_weight * roi_score +                           # 0.20
                self.battery_health_weight * battery_health_score +     # 0.10
                self.roof_area_weight * roof_area_score +               # 0.10
                self.system_balance_weight * system_balance_score       # 0.05
            )
            
            # Apply penalties
            fitness -= battery_ratio_penalty
            fitness -= panel_count_penalty
            
            # Clamp to 0-100
            fitness = min(100.0, max(0.0, fitness))
            
            # ============ RETURN METRICS ============
            metrics = {
                'grid_dependency': round(grid_dependency, 2),
                'solar_utilization': round(solar_util_score, 2),
                'solar_contribution_ratio': round(solar_contribution_ratio, 4),
                'solar_generated': round(total_solar_available, 2),
                'solar_used_directly': round(solar_used, 2),
                'battery_charged': round(battery_charged, 2),
                'battery_discharged': round(battery_discharge, 2),
                'grid_reduction_score': round(grid_reduction_score, 2),
                'roi_percent': round(roi_percent, 2),
                'roi_score': round(roi_score, 2),
                'estimated_savings': round(annual_savings, 2),
                'annual_savings': round(annual_savings, 2),
                'effective_tariff_per_kwh': round(grid_tariff, 2),
                'battery_health_score': round(battery_health_score, 2),
                'avg_soc': round(avg_soc, 2),
                'roof_utilization_ratio': round(roof_utilization_ratio, 4),
                'roof_area_score': round(roof_area_score, 2),
                'battery_solar_ratio': round(battery_solar_ratio, 4),
                'system_balance_score': round(system_balance_score, 2),
                'panel_count': candidate.solar_panels_count,
                'panel_count_penalty': round(panel_count_penalty, 2),
                'battery_ratio_penalty': round(battery_ratio_penalty, 2),
                'total_panel_area_m2': round(candidate.total_panel_area_m2, 2),
                'installation_cost': round(candidate.installation_cost, 2),
                'total_cost': round(candidate.total_cost, 2),
                'fitness': round(fitness, 2),
                'budget_battery_conflict': getattr(self, '_budget_battery_warning', False),
                'fitness_breakdown': {
                    'solar_utilization': round(self.solar_utilization_weight * solar_util_score, 2),
                    'grid_reduction': round(self.grid_reduction_weight * grid_reduction_score, 2),
                    'roi': round(self.roi_weight * roi_score, 2),
                    'battery_health': round(self.battery_health_weight * battery_health_score, 2),
                    'roof_area': round(self.roof_area_weight * roof_area_score, 2),
                    'system_balance': round(self.system_balance_weight * system_balance_score, 2),
                    'penalties': round(battery_ratio_penalty + panel_count_penalty, 2)
                },
                'status': 'VALID'
            }
            
            return fitness, metrics
            
        except Exception as e:
            return 0.0, {
                'grid_dependency': 100.0,
                'solar_utilization': 0.0,
                'roi_percent': 0.0,
                'estimated_savings': 0.0,
                'annual_savings': 0.0,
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
