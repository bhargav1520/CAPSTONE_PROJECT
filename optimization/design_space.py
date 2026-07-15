"""
Design Space Module
Generate valid combinations of solar system sizes and battery capacities.
"""

import math
from typing import List, Dict
from dataclasses import dataclass
from .component_loader import ComponentLoader, SolarPanel, Battery


@dataclass
class CandidateSolution:
    """Represents a candidate system configuration with component model selection."""
    solar_kw: float
    battery_kwh: float
    solar_panels_count: int
    battery_units: int
    total_cost: float
    solar_panel_id: str
    battery_id: str
    panel_efficiency: float = 0.0  # Efficiency of selected panel model
    panel_area_m2: float = 0.0  # Area per panel in m²
    total_panel_area_m2: float = 0.0  # Total panel area required
    total_roof_area_m2: float = 0.0  # Total roof area required
    battery_efficiency: float = 0.0  # Efficiency of selected battery model
    solar_cost: float = 0.0  # Cost of solar system
    battery_cost: float = 0.0  # Cost of battery system
    installation_cost: float = 0.0  # 15% installation overhead
    battery_solar_ratio: float = 0.0  # Battery-to-solar ratio

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'solar_kw': round(self.solar_kw, 2),
            'battery_kwh': round(self.battery_kwh, 2),
            'solar_panels_count': self.solar_panels_count,
            'battery_units': self.battery_units,
            'total_cost': round(self.total_cost, 2),
            'solar_panel_id': self.solar_panel_id,
            'battery_id': self.battery_id,
            'panel_efficiency': round(self.panel_efficiency, 4),
            'total_panel_area_m2': round(self.total_panel_area_m2, 2),
            'total_roof_area_m2': round(self.total_roof_area_m2, 2),
            'battery_efficiency': round(self.battery_efficiency, 4),
            'battery_solar_ratio': round(self.battery_solar_ratio, 4),
            'installation_cost': round(self.installation_cost, 2)
        }


class DesignSpace:
    """Generate and manage design space of candidate solutions."""

    def __init__(
        self,
        component_loader: ComponentLoader,
        solar_min_kw: float = 1.0,
        solar_max_kw: float = 15.0,
        battery_min_kwh: float = 0.0,
        battery_max_kwh: float = 20.0,
        step_solar_kw: float = 1.0,
        step_battery_kwh: float = 2.0,
        available_roof_area_m2: float = 50.0  # Available roof area for panels
    ):
        """
        Initialize design space generator with real-world constraints.
        
        Args:
            component_loader: ComponentLoader instance
            solar_min_kw: Minimum solar system size (kW)
            solar_max_kw: Maximum solar system size (kW)
            battery_min_kwh: Minimum battery capacity (kWh)
            battery_max_kwh: Maximum battery capacity (kWh)
            step_solar_kw: Step size for solar generation (default 1 kW)
            step_battery_kwh: Step size for battery capacity (default 2 kWh)
            available_roof_area_m2: Maximum available roof area in m² (default 50)
        """
        self.component_loader = component_loader
        self.solar_min_kw = solar_min_kw
        self.solar_max_kw = solar_max_kw
        self.battery_min_kwh = battery_min_kwh
        self.battery_max_kwh = battery_max_kwh
        self.step_solar_kw = step_solar_kw
        self.step_battery_kwh = step_battery_kwh
        self.available_roof_area_m2 = available_roof_area_m2
        
        self.solar_panels = component_loader.get_solar_panels()
        self.batteries = component_loader.get_batteries()

    def calculate_solar_panels_needed(self, solar_kw: float) -> Dict:
        """
        Calculate number of solar panels needed for a given capacity.
        
        Args:
            solar_kw: Required solar capacity in kW
            
        Returns:
            Dictionary with panel counts and costs for each panel model
        """
        results = {}
        solar_w = solar_kw * 1000  # Convert to Watts
        
        for panel in self.solar_panels:
            panels_needed = math.ceil(solar_w / panel.rated_power_w)
            actual_capacity_w = panels_needed * panel.rated_power_w
            actual_capacity_kw = actual_capacity_w / 1000
            total_cost = panels_needed * panel.cost_per_panel
            
            results[panel.panel_id] = {
                'panels_count': panels_needed,
                'actual_capacity_kw': actual_capacity_kw,
                'total_cost': total_cost
            }
        
        return results

    def calculate_battery_units_needed(self, battery_kwh: float) -> Dict:
        """
        Calculate number of battery units needed for a given capacity.
        
        Args:
            battery_kwh: Required battery capacity in kWh
            
        Returns:
            Dictionary with battery counts and costs for each battery model
        """
        results = {}
        
        # If 0 kWh, no batteries needed
        if battery_kwh == 0:
            for battery in self.batteries:
                results[battery.battery_id] = {
                    'units': 0,
                    'actual_capacity_kwh': 0,
                    'total_cost': 0
                }
            return results
        
        for battery in self.batteries:
            units_needed = math.ceil(battery_kwh / battery.capacity_kwh)
            actual_capacity_kwh = units_needed * battery.capacity_kwh
            total_cost = units_needed * battery.cost
            
            results[battery.battery_id] = {
                'units': units_needed,
                'actual_capacity_kwh': actual_capacity_kwh,
                'total_cost': total_cost
            }
        
        return results

    def estimate_required_solar_capacity(self, daily_load_kwh: float, average_peak_sun_hours: float = 4.5) -> float:
        """
        Estimate required solar capacity for a given daily load.
        
        Engineering Feasibility Check:
        Minimum solar capacity should be able to generate sufficient energy over the day.
        
        Formula:
            required_solar_capacity_kw = daily_load_kwh / average_peak_sun_hours
        
        Args:
            daily_load_kwh: Daily load in kWh
            average_peak_sun_hours: Average peak sun hours per day (default 4.5)
            
        Returns:
            Estimated required solar capacity in kW
        """
        if average_peak_sun_hours <= 0:
            return 0.0
        return daily_load_kwh / average_peak_sun_hours

    def is_solar_adequate(self, solar_kw: float, daily_load_kwh: float, average_peak_sun_hours: float = 4.5) -> bool:
        """
        Check if solar capacity is adequate for the given load.
        
        Args:
            solar_kw: Solar capacity in kW
            daily_load_kwh: Daily load in kWh
            average_peak_sun_hours: Average peak sun hours per day
            
        Returns:
            True if solar capacity is adequate, False otherwise
        """
        required_solar = self.estimate_required_solar_capacity(daily_load_kwh, average_peak_sun_hours)
        return solar_kw >= required_solar * 0.8  # Allow 20% margin

    def validate_engineering_feasibility(self, candidate: 'CandidateSolution', 
                                         monthly_load_kwh: float, 
                                         average_peak_sun_hours: float = 4.5) -> Dict:
        """
        Validate engineering feasibility of a candidate solution.
        
        Checks:
        1. Solar capacity is adequate for the load
        2. Battery-to-solar ratio is reasonable (<2.0)
        3. Total system is not oversized (solar kW < 3x minimum requirement)
        
        Args:
            candidate: CandidateSolution to validate
            monthly_load_kwh: Monthly load in kWh
            average_peak_sun_hours: Average peak sun hours per day
            
        Returns:
            Dictionary with validation results
        """
        daily_load_kwh = monthly_load_kwh / 30.0
        required_solar = self.estimate_required_solar_capacity(daily_load_kwh, average_peak_sun_hours)
        
        results = {
            'is_feasible': True,
            'required_solar_kw': round(required_solar, 2),
            'actual_solar_kw': candidate.solar_kw,
            'solar_adequate': candidate.solar_kw >= required_solar * 0.8,
            'battery_solar_ratio': round(candidate.battery_kwh / candidate.solar_kw, 2) if candidate.solar_kw > 0 else 0,
            'battery_solar_ratio_ok': (candidate.battery_kwh / candidate.solar_kw <= 2.0) if candidate.solar_kw > 0 else True,
            'not_oversized': candidate.solar_kw <= required_solar * 3.0,
            'issues': []
        }
        
        if not results['solar_adequate']:
            results['issues'].append(f"Solar capacity {candidate.solar_kw}kW is insufficient for {daily_load_kwh:.1f}kWh daily load (needs ~{required_solar:.1f}kW)")
            results['is_feasible'] = False
        
        if not results['battery_solar_ratio_ok']:
            results['issues'].append(f"Battery-to-solar ratio {results['battery_solar_ratio']} exceeds maximum 2.0")
            results['is_feasible'] = False
        
        if not results['not_oversized']:
            results['issues'].append(f"Solar capacity {candidate.solar_kw}kW is excessively oversized (max {required_solar * 3.0:.1f}kW)")
            results['is_feasible'] = False
        
        return results

    def create_candidate_solution(self, solar_kw: float, battery_kwh: float) -> CandidateSolution:
        """
        Create a fully populated CandidateSolution with installation overhead, 
        efficiencies, panel area, and battery-to-solar ratio.
        """
        solar_results = self.calculate_solar_panels_needed(solar_kw)
        battery_results = self.calculate_battery_units_needed(battery_kwh)
        
        best_solar_id, best_solar = min(solar_results.items(), key=lambda x: x[1]['total_cost'])
        best_battery_id, best_battery = min(battery_results.items(), key=lambda x: x[1]['total_cost'])
        
        panel_obj = self.component_loader.get_panel_by_id(best_solar_id)
        battery_obj = self.component_loader.get_battery_by_id(best_battery_id)
        
        panel_efficiency = panel_obj.efficiency if panel_obj else 0.20
        panel_area_m2 = panel_obj.area_m2 if panel_obj else 2.0
        total_panel_area_m2 = best_solar['panels_count'] * panel_area_m2
        battery_efficiency = battery_obj.efficiency if battery_obj else 0.92
        
        solar_cost = best_solar['total_cost']
        battery_cost = best_battery['total_cost']
        installation_cost = (solar_cost + battery_cost) * 0.15  # 15% installation overhead
        total_cost = solar_cost + battery_cost + installation_cost
        
        battery_solar_ratio = battery_kwh / solar_kw if solar_kw > 0 else 0.0
        
        return CandidateSolution(
            solar_kw=solar_kw,
            battery_kwh=battery_kwh,
            solar_panels_count=best_solar['panels_count'],
            battery_units=best_battery['units'],
            total_cost=total_cost,
            solar_panel_id=best_solar_id,
            battery_id=best_battery_id,
            panel_efficiency=panel_efficiency,
            panel_area_m2=panel_area_m2,
            total_panel_area_m2=total_panel_area_m2,
            total_roof_area_m2=total_panel_area_m2,
            battery_efficiency=battery_efficiency,
            solar_cost=solar_cost,
            battery_cost=battery_cost,
            installation_cost=installation_cost,
            battery_solar_ratio=battery_solar_ratio
        )

    def generate_design_space(self) -> List[CandidateSolution]:
        """
        Generate all valid candidate solutions within design space.
        
        Returns:
            List of CandidateSolution objects
        """
        candidates = []
        
        # Iterate through solar sizes
        solar_values = self._generate_range(
            self.solar_min_kw,
            self.solar_max_kw,
            self.step_solar_kw
        )
        
        # Iterate through battery sizes (including 0)
        battery_values = self._generate_range(
            self.battery_min_kwh,
            self.battery_max_kwh,
            self.step_battery_kwh
        )
        
        for solar_kw in solar_values:
            for battery_kwh in battery_values:
                candidate = self.create_candidate_solution(solar_kw, battery_kwh)
                candidates.append(candidate)
        
        return candidates

    def generate_random_solution(self) -> CandidateSolution:
        """
        Generate a random valid solution within design space.
        
        Returns:
            Random CandidateSolution
        """
        import random
        
        solar_values = self._generate_range(
            self.solar_min_kw,
            self.solar_max_kw,
            self.step_solar_kw
        )
        battery_values = self._generate_range(
            self.battery_min_kwh,
            self.battery_max_kwh,
            self.step_battery_kwh
        )
        
        solar_kw = random.choice(solar_values)
        battery_kwh = random.choice(battery_values)
        
        return self.create_candidate_solution(solar_kw, battery_kwh)

    def filter_by_budget(self, candidates: List[CandidateSolution], budget: float) -> List[CandidateSolution]:
        """
        Filter candidates that exceed budget.
        
        Args:
            candidates: List of candidate solutions
            budget: Budget constraint in ₹
            
        Returns:
            Filtered list of candidates within budget
        """
        return [c for c in candidates if c.total_cost <= budget]

    @staticmethod
    def _generate_range(start: float, end: float, step: float) -> List[float]:
        """Generate range of values with given step."""
        values = []
        current = start
        while current <= end + 1e-6:  # Add small epsilon for floating point comparison
            values.append(round(current, 2))
            current += step
        return values

    def print_sample_solutions(self, count: int = 5):
        """Print sample candidate solutions."""
        candidates = self.generate_design_space()
        print("\n" + "="*80)
        print("DESIGN SPACE SAMPLE (First {} candidates)".format(min(count, len(candidates))))
        print("="*80)
        print(f"{'Solar (kW)':<12} {'Battery (kWh)':<15} {'Panels':<8} {'Units':<8} {'Cost (₹)':<15}")
        print("-"*80)
        for candidate in candidates[:count]:
            print(f"{candidate.solar_kw:<12.1f} {candidate.battery_kwh:<15.1f} {candidate.solar_panels_count:<8} {candidate.battery_units:<8} ₹{candidate.total_cost:>12,.0f}")
        print("="*80 + "\n")
