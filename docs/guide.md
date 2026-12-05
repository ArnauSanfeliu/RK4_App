# RK4 solver - User guide

The RK4 solver lets you **draw a genetic circuit as blocks** and **simulate it** as a set of ordinary differential equations (ODEs), integrated with the 4th-order Runge-Kutta method. You can tune every parameter with sliders while the simulation runs.

The app is divided in two main parts: 
1. Results screen: where the simulation is run and parameters tuned.
2. Editor screen: divided in three tabs, allows for the creation of the circuit. 
- The Circuit tab consists in the blackboard where the block diagram will go, entering the circuit logic itself.
- The Environment tab consists in the environment control and initial conditions, i.e., it is where the external inputs are controlled and initial conditions are set.
- The Animation tab consists in the simulation and animation settings.

## Intended flow & quick guide

1. On the menu, press **Enter RK4 solver**. You arrive at the **results screen**.
2. A new circuit is needed to start simulating, so click on the **New circuit** on the circuits visor. the **Circuit editor** will open.
3. Click a block in the *Blocks* list (or press its letter) and click on the board to place it.
4. Drag from an output pin to an input pin to link two blocks.
5. Give each species a name, then press **Next tab** or **Environment tab**.
6. Once on the environment tab, make sure the circuit is the intended, set initial concentrations if needed, and adjust the different methods of binding, cell import and export and catalysis depending on the cricuit's needs.
7. Again, click on the **Next** button or the **Animation tab**.
8. On the animation tab, set the solving method, the timestep size and the stop time is needed. Default options are enough for the majority of circuits.
9. Save the circuit by clicking on **Save & close** (`Ctrl+S`). Name it.
10. On the results screen, set the desired parameter values by pressing `Ctrl+Click` or moving the slider.
11. Choose as many species as needed in the plot by selecting them on the dropdown and pressing **+**. Press **Play** to run the simulation.

<details><summary>Numerical instabilities note</summary>

In some specific circuits, numerical instabilities can appear in form of exagerated and abrupt oscillations. Try reducing the timestep size. A timestep of 0.01 should solve most of the issues.
If that does not resolve ths issue, contact with us using the **Contact us** button on the footer of send feedback using the forms that appears from pressing **Feedback**.

![Numerical instability shown every 100 seconds. Solved by reducing the timestep](img/numerical_instability.png)

</details>

## The screens

### Results screen

- **Circuits** (top left): click to select, double click to edit, right click to rename, duplicate or delete. Rest the mouse on the selected circuit to see a circuit preview.
- **Parameters** (bottom left): one slider per parameter. `Ctrl+click` a slider to type a value. Tick **restart on change** to restart the run every time a slider moves.
- **Plots**: pick a species and press **+**. Drag or zoom a plot to look at older values; **Reset view** follows the run again. **Analysis** adds markers such as `t50`.
- **Top bar**: **Play / Pause**, **Step** (one `dt`), **Reset** (back to t = 0, keeping the slider values), the speed, and **User guide**.

### Circuit tab (editor)

This is the board. Every block is a node; links carry species from one block to the next.

- The **pin colour** tells its role: amber = a concentration, red = repression terminal, green = activation terminal or degradation, blue = a species that is consumed or bound, cyan = an extracellular species.
- Links that make no sense are refused when trying to be created, and the hint panel says why.
- **Drag a wire into empty space** to create the block that belongs at its other end, already linked. It works both for dragging links from output pins and from input pins
- Right click a block to rename it, duplicate it, collapse it or give it your own hint. These hints will show when hovering over the block on the right hint panel.
- The **hint panel** (right) explains whatever is under the mouse. The **Diagnostics** panel shows errors (red, they block saving) and warnings (yellow).

### Environment tab

Everything that is part of the *experiment* rather than of the circuit:

- **Extracellular supplies**: how each species in the medium is added over time. For more information view Supply modes.
- **Initial concentrations** of every species.
- **Blocks with options**: transport mode, kinetics, binding mode and stoichiometry (`n1`, `n2`).

**Click a card** to select it: the block is highlighted in the preview and its hint stays on the right until you select another card, click empty space or press `Esc`.

### Animation tab

The integration method (**RK4** or **Euler**), the time step `dt`, the speed the run starts at, and an optional time at which it pauses by itself.

## Blocks

| Block | Shortcut | What it adds to the equations |
|---|---|---|
| **Production** | `P` | `alfa` (for constitutive production) or `beta · H_rep · H_act` (Hill terms) |
| **Degradation** | `D` | `-delta · X` |
| **Complex formation** | `B` | `n1 A + n2 B <-> C`, rapid equilibrium or kinetic |
| **Extracellular species** | `E` | a molecule in the medium and its supply |
| **Cell entry** | `I` | transport from the medium into the cell |
| **Export** | `O` | transport from the cell into the medium |
| **Catalysis** | `C` | `kcat · E · S / (Km + S)`, the substrate is consumed |
| **Link probe** | `L` | plots the term flowing through a link |
| **Custom term** | `K` | coming soon |

Blocks can be collapsed by right clicking and selecting the **Collapse** option. It does not change the functionality of the block, it is just for aesthetic and convenience purposes.

### Hill terms

- Repression: `K^n / (K^n + R^n)`
- Activation: `A^n / (K^n + A^n)`

With both terminals wired, the production rate is `beta` times both factors.

### Rapid equilibrium or kinetic binding

- **Rapid equilibrium**: use it when binding is much faster than everything else. The program integrates the *totals* (`A_tot = A + n1 · C`) and solves the free forms and the complex at every step from `KD`. Initial values of A and B are totals.
- **Kinetic**: the complex is an ordinary variable, `v = kon · A^n1 · B^n2 - koff · C`. Use it when binding is not fast compared with the rest.

A species can take part in only one rapid-equilibrium binding.

### Supply modes (Extracellular species)

| Mode | Added to `d[S]/dt` |
|---|---|
| Bolus at t=0 | nothing (only `ext0` at the start) |
| Constant infusion | `k` |
| Pulse window | `k` between `t_on` and `t_off` |
| Linear ramp | `k · t` |
| Sinusoid | `k · (1 + sin(2 pi t / T_period)) / sin_range` |
| Decaying dose | `k · exp(-t / tau)` |

## Keyboard shortcuts

| Keys | Action | Details |
|---|---|---|
| Block letter (`P`, `D`, `B`...) | arm that block; click on the board to place it | The block icon will appear on the cursor, meaning it is loaded |
| `Esc` / right click | cancel the armed block | - |
| `Supr` or `Backspace` | delete the selected blocks and links | - |
| `Ctrl+C` / `Ctrl+V` | copy / paste the selected blocks | - |
| `Ctrl+Z` / `Ctrl+Y` | undo / redo | - |
| `Ctrl+S` | save and close the editor | The first time saving it will ask for the name. It can be changed by right-clicking the circuit on the results screen |
| `Ctrl+click` on a slider | type a value | As soon as a number is typed in, the value updates, so pausing the simulation when changing this way is recommended to see a smooth progression |

## Worked examples: 

<details><summary>Toggle switch</summary>

In nature, switch like circuits control a high number of processes, and allows the storage of information.
Let's say we have two arbitrary species, A and B. In this circuit, A will supress the production of B, while B supresses the production of A. At the same time, Each specie degrades at a its own rate delta_A and delta_B, repectively.
The finished circuit is in `examples/toggle_switch.json` (open the editor, press **Import...** and choose the file).

1. Place a **Production** node and name it `A`.
2. Add a **Degradation** node and link it to the production, or simply drag the degradation pin into empty space.
3. Repeat the first two steps for the block `B`. 
4. Link the function pins of each block to the repression pin of the other block. The circuit should look like this:

![Toggle switch circuit on the board](img/toggle_board.png)

5. Go to environemnt tab and set one specie's initial concentration higher than the other one. It does not matter which value you give it, but they must not have the same value if bistability is wanted.
6. Save and name it. Add `A` and `B` to the plot by selecting them on the dropdown and pressing **+**. Press **Play** to start the simulation.
7. See how the higher specie completely represses the other one. Once it is in the steady state, try slowly increasing the highest concentration specie's degradation and observe how it slowly decays. Observe how once the concentration of the low specie reaches the same value as the high specie, the roles swith.

![Role switch](img/toggle_switch.png)


</details>

<details><summary>Inducible GFP</summary>

An inducer, AHL, is added to the medium, diffuses into the cell and activates the expression of GFP. The finished circuit is in `examples/inducible_gfp.json` (open the editor, press **Import...** and choose the file).

1. Place an **Extracellular species** and name it `AHL`.
2. Place a **Cell entry** and name it `AHLin`. Link the cyan `species` pin of AHL to its `external` pin.
3. Place a **Production** and name it `GFP`. Link `internal` of the Cell entry to its green `activation` terminal.
4. Add a **Degradation** to each of `GFP` and `AHLin` (drag from their green `deg` pins into empty space).

![The inducible GFP circuit on the board](img/gfp_board.png)

5. Go to the **Environment** tab. On the AHL card, choose **Bolus at t=0** and set `ext0 = 5`.

![Environment tab with the AHL card selected](img/gfp_environment.png)

6. Press **Save & close**, add `AHLin` and `GFP` to the plot by selecting them on the dropdown and pressing **+**. Press **Play**.

![GFP follows AHL with a delay](img/gfp_results.png)

Now move the `K_act_GFP_AHLin` slider: a smaller K makes the cell respond to less inducer.

</details>


## Saving and sharing circuits

- **Save & close** keeps the circuit in the list of the results screen. **those circuits are not saved if the program closes**
- **Export...** (Environment tab) asks for a format and writes the circuit to a file:
  - **Circuit JSON (.json)**: the program's own format, plain text, good for sharing and version control.
  - **SBML model (.xml)**: the standard format of systems biology (SBML Level 3 Version 2). It opens in COPASI, libRoadRunner/Tellurium and other SBML tools, with the same equations, parameters and initial values.
- **Import...** (Circuit tab) reads either format back; the format is detected from the file.

## When something goes wrong

- **Red diagnostics** must be fixed before saving: a block without a species name, a Degradation not linked to anything...
- **"Error" in the status bar** of the results screen: the circuit compiled but a step failed (e.g. a division by zero) or the values diverged. Change the parameters and press **Reset**.
- **Values explode** with Euler: use RK4 or a smaller `dt` or contact us.
- **Values explode** with RK4: use a smaller `dt` or contact us.
