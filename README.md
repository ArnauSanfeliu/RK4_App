# RK4 solver

**A visual designer and simulator for genetic circuits.** Draw a circuit as blocks (production, degradation, complex formation, transport, catalysis...), and the program builds its ordinary differential equations and integrates them with a 4th-order Runge-Kutta method. Every parameter can be tuned with a slider while the simulation runs.

Its main objective is provide students with a platform where they can easily try their designed circuits or let them design and try their own. 

Solving parameter optimisation is not on the scope of this program.

Made by the **Vinesys iGEM team** (UPF Barcelona, iGEM 2026) - [team wiki](https://2026.igem.wiki/upf-barcelona/index.html).

## Who is it for

This application is thought to be useful for iGEM team members, highschool and undergraduate students who want to explore how genetic circuits behave in an easy and intuitive way and withouth writing any code. Using the circuit design module, one can easily translate a hand-drawn genetic circuit to a block diagram on the blackboard, and the software will simulate it and show the desired results.


## Features

- A user guide in its own window (`docs/guide.md`, with pictures).
- Different 8 fully functional block types (also referred as nodes): production, degradation, binding, extracellular specie, import and export, catalysis and a probe. The custom block is still not functional, since the text-to-operation module is not implemented yet.  
- Extracellular supplies: bolus, constant, pulse, ramp, sinusoid and decaying dose.
- Different solvers and solver configurations: RK4 or Euler (mostly for testing), configurable time step, real-time or maximum speed.
- Import / export as readable JSON or as **SBML Level 3** (opens in COPASI, Tellurium, libRoadRunner...). 
- The simulation core runs **without any window** (see *Use it from Python*).

## Installation

Requirements: **Python 3.10 or newer** (tested with 3.13) on Windows, macOS or Linux.

### 1. Check that Python is installed

- **Windows:** `py --version` (if that fails, try `python --version`)
- **macOS/Linux:** `python3 --version`

If there is no Python or the version is older than 3.10, install it from https://www.python.org/downloads/ or from the Microsoft Store. On Windows, tick **"Add python.exe to PATH"** during installation, then close and reopen the terminal.

### 2. Get the code

Recommended in visual studio code's terminal:

```bash
git clone https://gitlab.igem.org/2026/software/upf-barcelona/upf-software.git
cd upf-software/rk4-app
```

Make sure the working path ends in upf-software\rk4-app>. All the following commands are run inside `rk4-app`.

### 3. Create the virtual environment

- **Windows:** `py -m venv .venv` (or `python -m venv .venv` if `py` does not work)
- **macOS/Linux:** `python3 -m venv .venv`

On Debian/Ubuntu, if this fails with "ensurepip is not available", run `sudo apt install python3-venv` and try again.

### 4. Activate the virtual environment

- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **Windows (cmd):** `.venv\Scripts\activate.bat`
- **macOS/Linux:** `source .venv/bin/activate`

The prompt should now start with `(.venv)`. If PowerShell blocks the activation, run this once and try again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 5. Install the requirements

With the environment active:

```bash
python -m pip install -r requirements.txt
```

This installs `dearpygui==2.3.1` inside `.venv` only. `python -m pip` makes sure the `pip` used is the one from the environment.

### 6. Run the program

```bash
python main.py
```

Next time, you only need to repeat step 4 (activate) and then run `python main.py`. To leave the environment, run `deactivate`.

**Note:** the file dialogs use `tkinter`, which ships with Python on Windows and macOS. On some Linux distributions install it with `sudo apt install python3-tk`. Without it, the program falls back to its own dialog.

## Running

```bash
python main.py            # the simulator
python main.py --guide    # only the user guide
```

The program looks for its fonts in `fonts/` next to `main.py` (GeosansLight, freeware, and Lexend, SIL OFL; see `fonts/README.md`); if they are missing it starts with the default font.

## Reproducing the example

The worked example of the user guide (an inducer that enters the cell and activates GFP) is in `examples/inducible_gfp.json`.

1. `python main.py`, press **Enter RK4 solver**, then **New circuit**.
2. Press **Import...** and choose `examples/inducible_gfp.json`.
3. Press **Save & close**. On the results screen add `AHLin` and `GFP` to the plot and press **Play**.

The run stops at t = 30 with GFP ≈ 8.93 and AHLin ≈ 4.04 (RK4, dt = 0.05).

## Use it from Python (no window)

```python
from cCompiler import read_circuit_json
from cEngine import Engine

engine = Engine(read_circuit_json("examples/inducible_gfp.json"))
assert engine.error is None, engine.error
for _ in range(600):              # 600 steps of dt = 0.05 -> t = 30
    engine.step(0.05)
print(engine.value("GFP"))        # 8.926...
engine.set_param("K_act_GFP_AHLin", 0.5)   # parameters by their label
```

Useful for parameter scans or for comparing a model with lab data.

## How it works

```mermaid
flowchart LR
    A[Editor<br/>cGUI_BlackboardTab] -- export_graph --> B[(circuit graph<br/>.json)]
    B --> C[cCompiler<br/>graph -> operators]
    D[cBlocks<br/>block types] --> C
    C --> E[cModel<br/>RK4 / Euler]
    E --> F[cEngine]
    F --> G[cSimRunner<br/>real-time clock]
    G --> H[Results screen<br/>cGUI_result]
```

Each block type (`cBlocks.py`) knows which derivatives it contributes to and pushes its terms as stack operators (`cBareBones.py`). The compiler groups the terms by species, and the solver evaluates the operator list four times per RK4 step.

| File | Role |
|---|---|
| `main.py` | entry point |
| `cResources.py` | resource paths and fonts |
| `cBlocks.py` | block catalogue: pins, parameters, equations, hints |
| `cCompiler.py` | circuit reading and compilation |
| `cSBML.py` | SBML export and import |
| `cBareBones.py` | stack operators and the rapid-equilibrium solver |
| `cModel.py`, `cEngine.py`, `cSimRunner.py` | solver, compiled circuit, clock |
| `cGUI_*.py` | screens and tabs (Dear PyGui) |
| `cRichText.py` | small Markdown renderer for hints and the guide |
| `cBlockIcons.py` | block icons |
| `docs/guide.md` | user guide (edit it freely; pictures in `docs/img/`) |
| `examples/` | example circuits |

**Adding a block:** write a `BlockSpec` subclass in `cBlocks.py` (pins, parameters, `compile()`), add it to `BLOCK_CATALOG` and, optionally, an icon in `cBlockIcons.py`. The palette and the editor pick it up automatically. `CONTRIBUTING.md` explains this step by step.

## Contributing

`CONTRIBUTING.md` explains how to extend the program: adding operators, blocks and integrators, with worked examples and the checks to run. The changes to each version are recorded in `CHANGELOG.md`. The rules shared by the whole repository are in the root `CONTRIBUTING.md`.

## License

RK4 solver is released under the Apache License 2.0 (see `LICENSE` in the root of the repository). The fonts in `fonts/` have their own licences, listed in `fonts/README.md`.
