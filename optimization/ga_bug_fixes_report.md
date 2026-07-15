# 🧬 Resolved IEMS Genetic Algorithm Bug Fixes & Optimization Report

This report documents all Genetic Algorithm (GA) bugs that have been successfully resolved, with detailed explanations of the failure mechanisms, example scenarios, and exact resolutions.

---

## 1. Resolved Bugs & Fixes Overview

| # | Bug / Issue Identified | Failure Reason (Root Cause) | Resolution (Fix Applied) |
|---|---|---|---|
| **1** | **Catastrophically Negative Average Fitness** (e.g., `Avg: -226.71`) | Crossover/mutation produced children exceeding the budget. These children received a `-1000` penalty, dragging down the population average. | Added `_repair_candidate()` which dynamically shrinks the battery capacity (or solar capacity) in $0.5$ steps until the child is valid and within budget. |
| **2** | **Sub-optimal Sizing Output** (e.g., selecting $3.8\text{ kW}$ instead of $4.0\text{ kW}$) | Initial population generation and design space filtering used uninitialized `CandidateSolution` templates with `0.0` battery ratios and panel areas, triggering a false 40-point penalty and underestimating costs. | Unified all candidate instantiation under `DesignSpace.create_candidate_solution()` so that installation costs ($15\%$), panel areas, and battery ratios are computed correctly for all candidates. |
| **3** | **Battery Double-Efficiency Loss** | The battery model was applying efficiency on **both** charge and discharge, resulting in an $81\%$ round-trip efficiency when $90\%$ was configured. | Fixed in `BatteryModel`. Follows the standard NREL/HOMER model: store $100\%$ on charge, apply round-trip losses only at discharge output. |
| **4** | **Inaccurate Financial Savings & ROI** | The grid tariff was hardcoded at a flat ₹8/kWh. ROI was normalized against an impossible $100\%$ target. | Replaced flat tariff with a slab-weighted tiered tariff (avoided cost per unit tier). Normalized ROI against a realistic **$20\%$ annual return benchmark** for India. |
| **5** | **Premature Convergence & Disruptive Mutations** | Constant mutation delta ($\pm 2.0\text{ kW}$ solar) disrupted convergence in late generations. Tournament selection was too weak (size 3) and elite preservation was too low (1 individual). | Implemented an **adaptive mutation delta** (shrinking from $\pm 3.0\text{ kW}$ early to $\pm 0.9\text{ kW}$ late), increased elite size to $10\%$ (min 2), and scaled tournament size with population. |

---

## 2. Detailed Technical Explanations & Scenario Case Studies

### Bug 1: The Budget-Violation & Negative Average Fitness Bug
*   **Scenario:** During a run with a ₹5 Lakh budget, two valid parent solutions costing ₹480k and ₹460k are selected for reproduction.
*   **Failure Mechanism:** The arithmetic blend crossover mixes their genes and produces a child requiring $5.2\text{ kW}$ solar and $6\text{ kWh}$ battery, costing ₹520k (exceeding the ₹500k budget). The objective function detects the budget violation and returns a fitness of `-1000`. Because the GA had no repair mechanism, the population quickly filled up with over-budget children, pulling the average generation fitness down to **−226.71**.
*   **Resolution:** We added a recursive repair loop (`_repair_candidate`) inside the optimizer that dynamically shrinks the battery capacity (or solar capacity) in $0.5$ steps until the child is valid and within budget.

---

### Bug 2: The Uninitialized Candidate Solutions Bug
*   **Scenario:** In the **400 kWh/month** scenario, a **4.0 kW Solar + 4.0 kWh Battery** system costs ₹460,000 and is mathematically the most optimal system within the ₹5L budget (fitness = 49.72). However, the GA kept outputting a sub-optimal **3.8 kW Solar + 4.0 kWh Battery** system (fitness = 48.79).
*   **Failure Mechanism:** `DesignSpace.generate_random_solution()` instantiated `CandidateSolution` objects but left fields like `battery_solar_ratio` and `total_panel_area_m2` at their default values of `0.0`. When the GA initialized the population, the objective function evaluated these candidates and saw `battery_solar_ratio = 0.0` (which is $<1.0$), triggering a **40-point "undersized battery" penalty**, dropping their initial fitness to near-zero.
*   **Resolution:** We refactored `DesignSpace` and `optimizer.py` to instantiate all candidates using `create_candidate_solution()`, ensuring installation costs ($15\%$), panel areas, and battery ratios are computed correctly for all candidates (initial population, crossovers, and mutations).

---

### Bug 3: The Battery Double-Efficiency Loss Bug
*   **Scenario:** For a battery with $90\%$ configured efficiency, storing $2.0\text{ kWh}$ of excess daytime solar should yield $1.8\text{ kWh}$ of usable energy at night (representing a $10\%$ round-trip loss).
*   **Failure Mechanism:** In `BatteryModel`, the efficiency was applied during **both** charging and discharging:
    *   **Charge:** `charged = min(energy * self.efficiency, space)` $\to$ storing only $1.8\text{ kWh}$ in the SoC.
    *   **Discharge:** `delivered = discharged * self.efficiency` $\to$ removing $1.8\text{ kWh}$ from SoC but only delivering $1.62\text{ kWh}$ to the load.
    *   *Effective round-trip efficiency:* $0.90 \times 0.90 = 81\%$.
*   **Resolution:** We aligned the simulation logic with standard NREL/HOMER single-trip efficiency standards: store $100\%$ on charge, apply round-trip losses only at discharge output.
