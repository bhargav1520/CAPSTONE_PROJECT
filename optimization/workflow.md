# Genetic Algorithm Sizing Workflow

This document provides a detailed walkthrough of the execution flow and mechanics of the IEMS Sizing Genetic Algorithm.

---

## 1. Visual Sizing Workflow Graph

The diagram below illustrates the exact control flow, starting from user inputs, moving through components loading, design space generation, the main GA evolutionary loop, and concluding with the exported results:

```mermaid
graph TD
    %% Define Styles
    classDef input fill:#e1f5fe,stroke:#0288d1,stroke-width:2px;
    classDef process fill:#fff3e0,stroke:#f57c00,stroke-width:2px;
    classDef decision fill:#ede7f6,stroke:#5e35b1,stroke-width:2px;
    classDef output fill:#e8f5e9,stroke:#388e3c,stroke-width:2px;

    %% Workflow Nodes
    A["👤 User Inputs<br>(Consumption, Budget, Roof, Location)"]:::input
    
    %% Setup & Init
    B["📂 Load Components<br>(Datasets/solar_panel_dataset.csv<br>& Datasets/battery_dataset.csv)"]:::process
    C["📐 Generate Design Space<br>(All possible solar kW & battery kWh combinations)"]:::process
    D["💸 Budget Filtering<br>(Discard raw combinations > budget)"]:::process
    E["🧬 Seed Population<br>(30% Load-Aware Seeds + 70% Random Valid)"]:::process
    
    %% GA Evolutionary Loop
    LoopStart["🔁 Start Generation Loop"]:::process
    F["🔌 Evaluate Fitness<br>(Run hour-by-hour simulation<br>using HybridSystemSimulator)"]:::process
    G["🏆 Rank Sizing Solutions<br>(Sort population by Fitness Score)"]:::process
    H["Preserve Elites<br>(Copy top 10% best systems directly)"]:::process
    I["Parent Selection<br>(Adaptive Tournament Selection)"]:::process
    J["Arithmetic Crossover<br>(Blend genes with independent alphas)"]:::process
    K["Adaptive Mutation<br>(Perturb capacities with shrinking delta)"]:::process
    L["🛠️ Sizing Repair Loop<br>(Dynamically shrink battery size if over budget)"]:::process
    
    %% Loop Decisions
    Decide{"Generations<br>Completed?"}:::decision
    LoopEnd["Preserve Offspring & Elites<br>as Next Generation"]:::process
    
    %% Outputs
    M["📊 Best Sizing Configuration<br>(Optimal solar kW + battery kWh)"]:::output
    N["💾 Export Results<br>(latest_optimization_result.json)"]:::output

    %% Connectors
    A --> B
    B --> C
    C --> D
    D --> E
    E --> LoopStart
    LoopStart --> F
    F --> G
    G --> Decide
    
    %% Loop Body
    Decide -- "No" --> H
    H --> I
    I --> J
    J --> K
    K --> L
    L --> LoopEnd
    LoopEnd --> LoopStart
    
    %% Exit Loop
    Decide -- "Yes" --> M
    M --> N
```

---

## 2. File-by-File Code Working Flow

### 📂 Step 1: Input Collection & Resource Fetching (`main.py`)
1.  The user runs the module (`python -m optimization.main`).
2.  `main.py` prompts the user for monthly consumption (kWh), budget (₹), roof area ($\text{m}^2$), and location.
3.  It invokes `synthetic_load` to generate a 30-day hourly demand profile and queries the NASA POWER weather database to fetch historical solar irradiance for the selected coordinates.
4.  It initializes the components loader and starts the GA optimization run.

### 📂 Step 2: Component Spec Parsing (`component_loader.py`)
1.  `ComponentLoader` parses the CSV files in the `Datasets/` directory.
2.  It loads:
    *   **25 Solar Panel Models:** Extracting rated wattage, panel area ($\text{m}^2$), unit cost, degradation rates, and lifespans.
    *   **25 Battery Models:** Extracting storage capacity (kWh), maximum charge/discharge rates, efficiency, and cost.
3.  It exposes helper functions to retrieve panel or battery models by their ID.

### 📂 Step 3: Design Space Creation & Cost Sizing (`design_space.py`)
1.  `DesignSpace` generates a discrete 2D grid of combinations matching the bounds:
    *   **Solar PV:** $1.0\text{ kW}$ to $15.0\text{ kW}$ (steps of $0.5\text{ kW}$ or $1.0\text{ kW}$)
    *   **Battery:** $0.0\text{ kWh}$ to $40.0\text{ kWh}$ (steps of $1.0\text{ kWh}$ or $2.0\text{ kWh}$)
2.  For each grid coordinate, `create_candidate_solution()` finds the cheapest panel and battery combination.
3.  It calculates the physical panel count, required panel surface area, and total system cost (components + $15\%$ installation overhead).
4.  It discards any raw configurations that exceed the user's budget.

### 📂 Step 4: Hourly Performance Simulation (`objective_functions.py`)
1.  For each candidate configuration being evaluated, `ObjectiveFunction.evaluate()` instantiates the simulator:
    ```python
    simulator = HybridSystemSimulator(
        load_file=self.load_file,
        solar_kw=candidate.solar_kw,
        battery_kwh=candidate.battery_kwh,
        battery_charge_kw=candidate.battery_kwh / 2,     # 2-hour charge rate
        battery_discharge_kw=candidate.battery_kwh / 2,  # 2-hour discharge rate
        weather_irradiance_csv=self.weather_irradiance_file
    )
    simulator.run()
    summary = simulator.summary()
    ```
2.  The simulator runs hour-by-hour dispatch rules to output:
    *   `Grid Dependency (%)`
    *   `Solar Utilization (%)`
    *   `Average State of Charge (%)`
    *   `Annual Utility Bill Savings (₹)`
3.  It computes the 6-component fitness score. Sizing solutions that violate hard constraints (budget, roof area) are given a penalty score of `-1000`.

### 📂 Step 5: Population Evolution & Repopulation (`optimizer.py`)
1.  `GeneticAlgorithmOptimizer` seeds the first generation of sizing configurations.
2.  It loops for the configured generations:
    *   **Selection:** Chooses parents using an adaptive tournament size.
    *   **Crossover:** Blends parent sizing genes using separate random blending factors for solar capacity and battery capacity.
    *   **Mutation:** Introduces random noise to solar or battery capacity. The delta size shrinks over generations (adaptive mutation scale).
    *   **Repair:** Budget-violating offspring are dynamically repaired by stepping down battery size.
    *   **Elitism:** Preserves the top $10\%$ best sizing configurations.

---

## 3. Concrete Example Sizing Walkthrough

Let's follow the sizing path for a Bangalore household consuming **$400\text{ kWh/month}$** with a **₹5 Lakh budget** and **$50\text{ m}^2$ roof**:

### Phase A: Setup
*   **Target Load Profile:** $400\text{ kWh/month}$ load is synthesized, showing an average hourly load of $0.55\text{ kW}$ and peaks around $0.95\text{ kW}$.
*   **Irradiance profile:** Loaded Bangalore winter data (~$4.5$ peak sun hours).
*   **Design Space:** Evaluates combinations. Sizing combinations costing $\le \text{₹500,000}$ are retained.

### Phase B: Evolution Run
1.  **Generation 1:** The GA creates a population. A candidate like **$6.0\text{ kW}$ Solar + $6.0\text{ kWh}$ Battery** costs ₹700,000. It is over-budget, so it is filtered out or repaired to a smaller battery.
2.  **Generation 10:** The population converges towards BSR ratios of $1.0$.
3.  **Generation 30:** Configurations with $4.0\text{ kW}$ solar and $4.0\text{ kWh}$ battery are scoring highest because:
    *   They utilize ₹460,000 (just under the ₹5L budget).
    *   They fit on the roof (requiring only $20.5\text{ m}^2$).
    *   They maintain a balanced BSR of $1.0\text{ kWh/kW}$, avoiding BSR penalties.
4.  **Generation 50:** The GA outputs **$4.0\text{ kW}$ Solar + $4.0\text{ kWh}$ Battery** as the mathematically optimal solution.
