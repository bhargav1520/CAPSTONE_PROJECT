# Optimization Engine — Sizing Genetic Algorithm

This module implements a Genetic Algorithm (GA) to find the optimal size of a household rooftop solar PV array and battery energy storage system. It balances grid independence, solar self-consumption, physical limits, and financial return.

---

## 1. Folder Structure & Code Files

```text
optimization/
├── main.py                 ← Interactive CLI entry point
├── optimizer.py            ← GA core evolution & operators
├── objective_functions.py  ← Multi-objective fitness evaluator
├── design_space.py         ← Sizing combination & feasibility constraints
├── component_loader.py     ← Panel & battery CSV dataset parser
├── workflow.md             ← Sizing workflow details & flowchart
└── README.md               ← This file
```

---

## 2. Key Terminology (Simple Definitions)

*   **Solar Curtailment (Wasted Solar):** 
    Solar panels produce electricity when the sun shines. If your home's load is low and your battery is already fully charged, the excess solar power cannot be used or stored. This unused solar energy is curtailed (wasted).
*   **Solar Utilization:** 
    The percentage of generated solar energy that is actually consumed by the house (either directly or stored in the battery for night use) instead of being wasted.
*   **Grid Dependency:** 
    The proportion of your total household electricity consumption imported from the utility grid. Higher solar PV and battery capacities reduce grid dependency.
*   **Mutation (in Genetic Algorithms):** 
    The process of introducing small, random variations to the solar or battery sizing genes during the evolutionary search. This helps the GA explore new configurations and prevents it from getting stuck in a local optimum.
*   **Battery-to-Solar Ratio (BSR):** 
    Calculated as $\text{Battery capacity (kWh)} / \text{Solar capacity (kW)}$. For residential systems, a balanced ratio is $1.0\text{ kWh/kW}$ to $1.5\text{ kWh/kW}$.

---

## 3. Core Sizing Calculations (With Examples)

The optimization engine evaluates and ranks candidate sizing configurations using three core calculations:

### 3.1 Battery-to-Solar Ratio (BSR)
The BSR determines if the system components are balanced.
*   **Formula:**
    $$\text{BSR} = \frac{\text{Battery Sizing (kWh)}}{\text{Solar Sizing (kW)}}$$
*   **Example:** A system with $4.0\text{ kW}$ solar and $4.0\text{ kWh}$ battery has:
    $$\text{BSR} = \frac{4.0\text{ kWh}}{4.0\text{ kW}} = 1.0\text{ (Optimal BSR)}$$
    If the BSR drops below $1.0$, a soft penalty of **$-40$ points** is subtracted from the fitness score to prevent undersizing the battery.

---

### 3.2 Slab-Weighted Electricity Tariff
Electricity billing in India uses a tiered slab structure (higher consumption units cost more per kWh). The optimizer calculates bills using these tiered rates to compute accurate annual financial savings.
*   **Domestic Billing Slabs (India):**
    *   $0 - 50\text{ kWh}$ $\to$ ₹3.00 / kWh
    *   $50 - 100\text{ kWh}$ $\to$ ₹4.50 / kWh
    *   $100 - 200\text{ kWh}$ $\to$ ₹6.00 / kWh
    *   $200 - 500\text{ kWh}$ $\to$ ₹8.00 / kWh
    *   $500+\text{ kWh}$ $\to$ ₹12.00 / kWh
*   **Example (Baseline Bill for 350 kWh/month):**
    1.  First 50 units: $50 \times \text{₹3.00} = \text{₹150}$
    2.  Next 50 units: $50 \times \text{₹4.50} = \text{₹225}$
    3.  Next 100 units: $100 \times \text{₹6.00} = \text{₹600}$
    4.  Remaining 150 units: $150 \times \text{₹8.00} = \text{₹1,200}$
    *   **Total Monthly Bill:** $\text{₹150} + \text{₹225} + \text{₹600} + \text{₹1,200} = \text{₹2,175}$
*   **Savings Calculation:** If the solar system reduces grid import to $200\text{ kWh/month}$, the new bill is $\text{₹150} + \text{₹225} + \text{₹600} = \text{₹975}$.
    *   **Monthly Savings:** $\text{₹2,175} - \text{₹975} = \text{₹1,200/month}$ (₹14,400/year).

---

### 3.3 6-Component Fitness Score
The overall fitness score (from $0$ to $100$) represents the candidate's quality:
$$\text{Fitness} = 0.30 \cdot \text{Solar Utilization} + 0.25 \cdot \text{Grid Reduction} + 0.20 \cdot \text{ROI Score} + 0.10 \cdot \text{Battery Health} + 0.10 \cdot \text{Roof Area Score} + 0.05 \cdot \text{System Balance} - \text{Penalties}$$
*   **ROI Sizing Score:** ROI is normalized against a realistic residential benchmark of **$20\%$ annual return**:
    $$\text{ROI Score} = \min\left(100.0, \frac{\text{ROI (\%)}}{20.0} \times 100\right)$$
*   **Hard Constraints:** Sizing solutions that exceed the budget or the available roof area are assigned a penalty score of **$-1000$** (immediate rejection).

---

## 4. GA Sizing Workflow

1.  **Initialize Population:** The GA creates an initial population of sizing candidates using a mix of random valid candidates ($70\%$) and load-targeted candidates ($30\%$) based on the monthly kWh load.
2.  **Evaluate Sizing:** The objective function calls `HybridSystemSimulator` in the `simulation_engine/` folder to run an hour-by-hour power dispatch simulation for each candidate, returning grid and solar utilization metrics.
3.  **Parent Selection:** Candidates are selected for reproduction using Tournament Selection (where tournament size scales with the population size).
4.  **Crossover & Mutation:** Sizing genes are blended during crossover using independent blending factors. Mutation adds random noise to capacities, shrinking by $70\%$ over the generations to allow fine-tuning.
5.  **Dynamic Repair:** If a child configuration exceeds the budget, the optimizer dynamically shrinks the battery capacity (or solar capacity) in $0.5$ steps until the system is valid and within budget.
6.  **Elitism:** The top $10\%$ best sizing configurations are carried forward directly to the next generation.

---

## 5. Crucial Sizing Guidelines

For a successful optimization, keep these budget and component sizing rules in mind:
*   **Budgeting:** Allocate at least ₹60,000 per kW of solar and ₹120,000 per kWh of battery capacity, plus a $15\%$ installation overhead. 
*   **Budget-Battery Conflict:** If your budget is too low, the optimizer will be forced to choose an undersized battery to fit within the cost limit. This conflict is flagged in the exported metrics as `budget_battery_conflict = True`.
*   **Developer Onboarding:** For a detailed file walkthrough, execution flow chart, and case study examples, refer to [workflow.md].
