# Intelligent Energy Management System (IEMS)

An integrated software suite to model, simulate, and optimize residential solar PV and battery energy storage systems (BESS) under real-world weather, component, and utility tariff conditions.

---

## 1. Project Directory Structure

The project is organized into modular directory components:

```text
CAPSTONE_PROJECT/
├── optimization/               ← Sizing Optimizer (Genetic Algorithm)
│   ├── main.py                 ← Interactive CLI entry point
│   ├── optimizer.py            ← GA core evolution & operators
│   ├── objective_functions.py  ← Multi-objective fitness evaluator
│   ├── design_space.py         ← Sizing combination & feasibility constraints
│   ├── component_loader.py     ← Panel & battery CSV dataset parser
│   └── README.md               ← Sizing optimizer documentation
├── simulation_engine/          ← Hour-by-hour System Simulator
│   ├── simulator.py            ← Main simulation wrapper & summaries
│   ├── energy_flow.py          ← Hourly power dispatch logic
│   ├── battery_model.py        ← Battery state & efficiency tracker
│   ├── solar_model.py          ← Solar PV output calculator
│   ├── load_model.py           ← Electricity load parser
│   └── weather_solar_fetch.py  ← NASA POWER weather data downloader
├── synthetic_load/             ← Markov-Chain Load Generator
│   ├── data_preprocessing.py   ← Smart meter data cleaner
│   ├── train_kmeans.py         ← Daily load profile clustering
│   ├── markov_model.py         ← Markov chain transition simulator
│   ├── validate_model.py       ← Validation metrics & graphing script
│   └── README.md               ← Load generator documentation
├── Datasets/                   ← Component Datasets
│   ├── solar_panel_dataset.csv ← 25 commercial PV panel models
│   └── battery_dataset.csv     ← 25 lithium-ion battery models
├── outputs/                    ← Generated Load & Weather Data
├── results/                    ← Exported Optimization Outputs (JSON/CSV)
└── requirements.txt            ← Third-party dependencies list
```

---

## 2. Project Workflow & Architecture

The system operates in three primary stages to synthesize profiles, simulate hourly energy dispatch, and optimize hardware sizes:

### Stage 1: Data Preparation
1.  **Load Generation:** The `synthetic_load` module processes smart meter data, clusters it into daily shapes, and uses a Markov Chain to generate a realistic hourly load profile (saved as a CSV in `outputs/`).
2.  **Solar Resource Fetching:** The weather downloader queries the NASA POWER API using coordinates (e.g., Bangalore) to fetch historical hourly solar irradiance data (saved as a CSV in `outputs/`).

### Stage 2: Sizing Optimization (Genetic Algorithm)
1.  The user specifies their monthly energy consumption, budget, roof area, and location.
2.  The optimization module (`optimization/`) loads the solar panels and battery models from the `Datasets/` directory.
3.  The Genetic Algorithm evaluates candidate sizes by passing them to the simulator to model a month of hourly system behavior.
4.  It iteratively evolves the sizing parameters to maximize savings and grid independence.

### Stage 3: Hourly Dispatch Simulation
During evaluation, the `simulation_engine/` models the electricity flow for every hour of the simulation period according to these rules:

```
                  ┌──────────────────────────────┐
                  │     Solar PV Generation      │
                  └──────────────┬───────────────┘
                                 │
                   [Direct Load Consumption]
                                 ▼
                  ┌──────────────────────────────┐
                  │    Satisfy House Demand      │
                  └──────────────┬───────────────┘
                                 │
                      [Excess Solar Stored]
                                 ▼
                  ┌──────────────────────────────┐
                  │    Charge Battery Storage    │
                  └──────────────┬───────────────┘
                                 │
                      [Surplus Solar Wasted]
                                 ▼
                  ┌──────────────────────────────┐
                  │    Solar Curtailment / Waste │
                  └──────────────────────────────┘
```

*   **Deficit Flow:** If solar generation is less than demand, the battery discharges to cover the load. If the battery is depleted, the remaining demand is imported from the utility grid.

---

## 3. Input & Output Specification

### Input Files
*   **Hourly Load profile (`outputs/monthly_synthetic_*.csv`):** Includes a datetime column and an hourly load column (in kWh).
*   **Irradiance profile (`outputs/weather_irradiance_*.csv`):** Includes hourly shortwave radiation (in $\text{W/m}^2$) or Global Horizontal Irradiance (GHI).

### Output Files
*   **`results/latest_optimization_result.json`:** Contains the final sizing configuration, component IDs, budget utilization, financial savings, and fitness score from the latest GA run.

---

## 4. Key Performance Indicators (KPIs)

*   **Grid Dependency:** The percentage of your household's total energy demand supplied by the utility grid.
*   **Solar Utilization:** The percentage of the total generated solar energy that was actually consumed by the household load (either directly or stored in the battery for later use).
*   **Solar Curtailment:** Solar energy generated during peak hours that could not be used or stored because the load was too small and the battery was already fully charged.
*   **Battery State of Charge (SoC):** The instantaneous remaining energy in the battery, tracked hourly between its minimum depth of discharge and maximum capacity.
*   **Slab-Weighted Tariff:** Billing calculated using tiered energy rates, reflecting domestic billing structures in India (avoiding the most expensive high-usage energy tiers).
*   **ROI (Return on Investment):** The ratio of annual grid bill savings to the total initial system cost (including installation overhead).

---

## 5. Quick Start Instructions

1.  Ensure you have Python installed, then install dependencies:
    ```bash
    pip install -r requirements.txt
    ```
2.  Run the interactive sizing optimization:
    ```bash
    python -m optimization.main
    ```
3.  Run the synthetic load generator training pipeline:
    ```bash
    python -m synthetic_load.data_preprocessing
    python -m synthetic_load.train_kmeans
    python -m synthetic_load.markov_model
    ```
