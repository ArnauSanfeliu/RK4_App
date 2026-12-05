# Changelog

This file records every notable change to RK4 solver. Changes to the repository as a whole are recorded in the root `CHANGELOG.md`.

We follow the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format, and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html). New changes go under **[Unreleased]** in one of these categories:

* **Added**: new features, blocks, operators or solvers.
* **Changed**: changes to existing behaviour.
* **Deprecated**: features that will be removed soon.
* **Removed**: features that have been removed.
* **Fixed**: bug fixes.
* **Security**: fixes for vulnerabilities.

When a change affects results (a different equation, a numerical fix) or the circuit file format, say so explicitly, so that users know their old runs or files may behave differently.

## [Unreleased]

### Added

* "Contributing" and "License" sections at the end of `README.md`, which point to `CONTRIBUTING.md`, `CHANGELOG.md`, the root `CONTRIBUTING.md` and the licences of the fonts.

### Changed

* `CONTRIBUTING.md`: branch names now start with the folder name (`rk4-app/block-conversion`), as described in the root `CONTRIBUTING.md`, and its line endings are now LF, like the other documents.
* `CHANGELOG.md`: release tags now start with the folder name (`rk4-app-v1.0.0`), so that they do not clash with the tags of the other projects.

### Fixed

* The installation steps in `README.md` now move into `upf-software/rk4-app` after cloning. They used to say `cd rk4-app`, which fails from the folder where the repository is cloned.

## [1.0.0] - 2026-10-20

The first public version, written by the Vinesys iGEM team (UPF Barcelona, iGEM 2026).

### Added

#### Circuit designer

* A blackboard editor where a genetic circuit is drawn as blocks connected by links. Pin colours show each pin's role, and only valid links are accepted.
* Eight working block types:
  * **Production**: constant rate, or a maximum rate times Hill repression and/or activation factors.
  * **Degradation**: first-order decay.
  * **Complex formation**: `n1 A + n2 B <-> C`, also as a homomultimer, in rapid-equilibrium or kinetic (mass action) mode.
  * **Catalysis**: Michaelis-Menten or mass action, with the substrate consumed and the enzyme kept.
  * **Extracellular species**: a molecule in the medium with an initial amount and an input mode.
  * **Cell entry** and **Export**: simple diffusion, facilitated diffusion or active transport, with the medium side scaled by the cell to medium volume ratio.
  * **Link probe**: plots the term flowing through a link and allows self-regulation loops.
* A **Custom term** block as a placeholder. It reports clearly that it cannot be simulated yet.
* Parameter labels built from the species involved (`delta_GFP`, `K_act_GFP_AHLin`) and made unique across the board.
* Only the parameters that enter the equation for the chosen options and connected pins are shown.
* Six extracellular input modes on the Environment tab: bolus, constant infusion, pulse window, linear ramp, sinusoid and decaying dose.
* A diagnostics panel that warns about unnamed species, unwired probes, unsupported equilibria and inaccurate solver settings.
* SBOL/SBGN style icons for every block.

#### Simulation

* A compiler that turns the circuit into a list of stack operators in reverse Polish notation, grouped by species.
* Fourth-order Runge-Kutta (default) and explicit Euler integrators with a configurable time step.
* A rapid-equilibrium solver for complex formation, based on a safeguarded Newton method with a reformulation that keeps precision when the limiting reactant is almost fully bound. Closed forms are used for `A <-> C` and homodimers.
* Real-time playback at 1x, 2x, 4x and 10x, a maximum-speed mode, single steps and an optional stop time.
* Live parameter sliders on the results screen while the simulation runs.
* Errors (an unsupported block, a division by zero, divergence) are shown in the status bar instead of crashing the program.
* A headless core (`cModel`, `cBareBones`, `cBlocks`, `cCompiler`, `cEngine`) that runs from plain Python without opening a window.

#### Files and interoperability

* Import and export of circuits as readable JSON (format version 1), with checks and defaults so that hand-written or older files still load.
* Export to SBML Level 3 Version 2, generated from the same operator list the simulator integrates. The full board travels in the annotation, so our own SBML files import back as the same circuit.
* Import of SBML files from other tools (COPASI, Tellurium...), rebuilt with the block catalogue. Anything that cannot be represented is listed in the import warnings.
* An option to export either the current parameter values or the block defaults.
* Example circuits in `examples/`: inducible GFP, toggle switch and biocontainment.

#### Interface and documentation

* A user guide with pictures, opened in its own window from the app or with `python main.py --guide`.
* Three visual themes (`default`, `vinesys`, `claude_dark`), selected with the `RK4_THEME` environment variable, and an extra zoom setting through `RK4_ZOOM`.
* DPI-aware rendering with sharp fonts at any display scaling.
* `README.md` with installation instructions for Windows, macOS and Linux.
* `CONTRIBUTING.md` explaining how to add operators, blocks and integrators.

### Known limitations

* The **Custom term** block cannot be simulated yet, because the text-to-operation module is not implemented.
* A species can take part in only one rapid-equilibrium binding.
* The diffusion coefficient `D` is stored for a future 2D plate model and does not affect the single-cell simulation.
* Only fixed-step integrators are supported.
* `Model.execute_solver()` silently does nothing for an unknown solver name.

[Unreleased]: https://gitlab.igem.org/2026/software/upf-barcelona/upf-software/-/compare/rk4-app-v1.0.0...main
[1.0.0]: https://gitlab.igem.org/2026/software/upf-barcelona/upf-software/-/tags/rk4-app-v1.0.0
