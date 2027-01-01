# RK4 solver

**A visual designer and simulator for genetic circuits.** Draw a circuit as blocks (production, degradation, complex formation, transport, catalysis...), and the program builds its ordinary differential equations and integrates them with a 4th-order Runge-Kutta method. Every parameter can be tuned with a slider while the simulation runs.

Its main objective is to give students a platform where they can easily try circuits they have designed, or design and try their own.

Parameter optimisation is outside the scope of this program.

Made by the **Vinesys iGEM team** (UPF Barcelona, iGEM 2026) - [team wiki](https://2026.igem.wiki/upf-barcelona/index.html).

## Who is it for

This application is meant for iGEM team members and for high school and undergraduate students who want to explore how genetic circuits behave in an easy and intuitive way, without writing any code. With the circuit designer, a hand-drawn genetic circuit can be turned into a block diagram on the blackboard, and the program simulates it and shows the results.

## Features

- A user guide in its own window (`app/docs/guide.md`, with pictures).
- Eight working block types (also called nodes): production, degradation, binding, extracellular species, cell entry and export, catalysis and a probe. The custom block does not work yet, because the text-to-operation module is not implemented.
- Extracellular supplies: bolus, constant, pulse, ramp, sinusoid and decaying dose.
- Two solvers: RK4, and Euler (mostly for testing), with a configurable time step, in real time or at maximum speed.
- Import and export as readable JSON or as **SBML Level 3** (opens in COPASI, Tellurium, libRoadRunner...).
- The simulation core runs **without any window** (see *Use it from Python*).

## Installation

Requirements: **Python 3.10 or newer** (tested with 3.12 and 3.13) on Windows, macOS or Linux.

### 1. Check that Python is installed

- **Windows:** `py --version` (if that fails, try `python --version`)
- **macOS/Linux:** `python3 --version`

If there is no Python or the version is older than 3.10, install it from https://www.python.org/downloads/ or from the Microsoft Store. On Windows, tick **"Add python.exe to PATH"** during installation, then close and reopen the terminal.

### 2. Get the code

Recommended in the Visual Studio Code terminal:

```bash
git clone https://github.com/ArnauSanfeliu/RK4_App.git
cd RK4_App
```

Make sure the working path ends in `RK4_App`. All the following commands are run from there.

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
python app/main.py
```

Next time, you only need to repeat step 4 (activate) and then run `python app/main.py`. To leave the environment, run `deactivate`.

**Note on file dialogs:** on macOS the program uses the system's own "Open" and "Save" dialogs. On Windows and Linux it uses `tkinter`, which ships with Python on Windows; on some Linux distributions install it with `sudo apt install python3-tk`. Without it, the program falls back to its own dialog.

## Running

```bash
python app/main.py            # the simulator
python app/main.py --guide    # only the user guide
```

The look can be changed with two environment variables:

- `RK4_THEME`: `claude_dark` (the default), `default` or `vinesys`.
- `RK4_ZOOM`: an extra zoom factor on top of the display scaling, for example `1.2`.

The fonts are in `app/fonts/`, and their licences are listed in `app/fonts/README.md`. If a font is missing, the program starts with the default font.

## Reproducing the example

The worked example of the user guide (an inducer that enters the cell and activates GFP) is in `app/examples/inducible_gfp.json`.

1. Run `python app/main.py`, press **Enter RK4 solver**, then **New circuit**.
2. Press **Import...** and choose `app/examples/inducible_gfp.json`.
3. Press **Save & close**. On the results screen add `AHLin` and `GFP` to the plot and press **Play**.

The run stops at t = 30 with GFP ≈ 8.93 and AHLin ≈ 4.04 (RK4, dt = 0.05).

## Use it from Python (no window)

Run this from inside the `app/` folder, where the modules are:

```python
from cCompiler import read_circuit_json
from cEngine import Engine

engine = Engine(read_circuit_json("examples/inducible_gfp.json"))
assert engine.error is None, engine.error
for _ in range(600):              # 600 steps of dt = 0.05 -> t = 30
    engine.step(0.05)
print(engine.value("GFP"))        # 8.926...
```

To change a parameter, call `engine.set_param("K_act_GFP_AHLin", 0.5)` before the steps. Parameters are set by their label. This is useful for parameter scans or for comparing a model with lab data.

## Running the tests

The tests load the example circuits and check that they still give the same results. From the root of the repository:

```bash
python -m pip install pytest
python -m pytest
```

They also run automatically on Windows, Linux and macOS on every push, in the **Actions** tab on GitHub.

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

### Repository layout

```
RK4_App/
├─ app/                  the application: everything a user needs to run it
├─ tests/                automatic tests (pytest)
├─ scripts/
│  └─ make_release.py    packages app/ for a release
├─ .github/workflows/    tests on every push, and the release workflow
├─ requirements.txt
├─ CHANGELOG.md
├─ CONTRIBUTING.md
└─ LICENSE
```

Inside `app/`:

| File | Role |
|---|---|
| `main.py` | entry point |
| `app.json` | version number |
| `cResources.py` | resource paths and fonts |
| `cBlocks.py` | block catalogue: pins, parameters, equations, hints |
| `cCompiler.py` | circuit reading and compilation |
| `cSBML.py` | SBML export and import |
| `cBareBones.py` | stack operators and the rapid-equilibrium solver |
| `cModel.py`, `cEngine.py`, `cSimRunner.py` | solver, compiled circuit, clock |
| `cGUI_*.py` | screens and tabs (Dear PyGui) |
| `cStyle.py` | colours, fonts and themes |
| `cRichText.py` | small Markdown renderer for hints and the guide |
| `cBlockIcons.py` | block icons |
| `docs/guide.md` | user guide (edit it freely; pictures in `docs/img/`) |
| `examples/` | example circuits |
| `assets/`, `fonts/` | icons and fonts |

**Adding a block:** write a `BlockSpec` subclass in `app/cBlocks.py` (pins, parameters, `compile()`), add it to `BLOCK_CATALOG` and, optionally, an icon in `app/cBlockIcons.py`. The palette and the editor pick it up automatically. `CONTRIBUTING.md` explains this step by step.

## Contributing

`CONTRIBUTING.md` explains how to extend the program (adding operators, blocks and integrators, with worked examples and the checks to run), how to submit a change and how to publish a release. The changes to each version are recorded in `CHANGELOG.md`.

## License

RK4 solver is released under the Apache License 2.0 (see `LICENSE` in the root of the repository). The fonts in `app/fonts/` have their own licences, listed in `app/fonts/README.md`.