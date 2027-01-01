# Contributing to RK4 solver

Thank you for wanting to build on RK4 solver. We are the Vinesys iGEM team (UPF Barcelona, iGEM 2026), and we wrote this guide so that anyone can add new biology to the simulator without first having to read the whole code base.

Most contributions fall into one of three kinds, and each has its own section:

| You want to add... | Example | Where it goes | Section |
|---|---|---|---|
| a new mathematical operation | a logarithm, a minimum, a delay | `cBareBones.py` | [Operators](#1-adding-an-operator-the-bare-bones) |
| a new kind of biological process | a conversion A to B, a riboswitch | `cBlocks.py` | [Blocks](#2-adding-a-block-a-new-model-term) |
| a new numerical method | Heun, RK45, implicit Euler | `cModel.py` | [Integrators](#3-adding-an-integrator) |

All the code lives in `app/`, and the file names in this guide are relative to it (`cBlocks.py` is `app/cBlocks.py`). The automatic tests are in `tests/`, at the root of the repository.

Please read [How the pieces fit](#0-how-the-pieces-fit) first. It is short, and it explains rules that every section below relies on. When your change is ready, [Submitting a change](#6-submitting-a-change) explains how to send it, and [Publishing a release](#7-publishing-a-release) how a new version is published.

---

## 0. How the pieces fit

A circuit goes through the program like this:

```
 board (GUI)  --export_graph-->  graph dict / .json
                                       |
                                       v
 cBlocks.BlockSpec  ----------->  cCompiler.compile_graph
 (one class per block type)            |  pushes operators
                                       v
                                 cModel.Model.step_list   <-- cBareBones operators
                                       |
                                       v
                                 Model.RK4 / Model.Euler  (calls step_list)
                                       |
                                       v
                                 cEngine.Engine  -->  cSimRunner.SimRunner  -->  cGUI_result
```

These are the layers, from the bottom up:

* **Model (`cModel.py`).** The model holds the names (`variables`) and an ordered list of operators (`step_list`). Running the list once (`solve_dS()`) writes the derivative of every state variable. The integrators only ever call `solve_dS()`; they know nothing about biology.
* **Operators (`cBareBones.py`).** Operators are the "bare bones": tiny instructions in reverse Polish notation that pop their operands from a stack and push the result. `Op_get("A")` pushes the value of A, `Op_prod()` multiplies the top two values, and `Op_set_der("A")` pops the result into dA/dt.
* **Blocks (`cBlocks.py`).** A `BlockSpec` describes one block type: its pins, parameters, drop-down options and, most importantly, `compile()`, which pushes the operators for its term of the equation.
* **Compiler (`cCompiler.py`).** The compiler reads the graph, declares variables and parameters in the model, asks every block for its terms, groups the terms by species, adds them together and closes each derivative with `Op_set_der`.
* **Engine and runner (`cEngine.py`, `cSimRunner.py`).** The engine wraps a compiled model and turns any error into a message instead of a crash. The runner is the clock that decides how many steps to take per frame.
* **GUI (`cGUI_*.py`).** Dear PyGui screens on top of everything.

### Rules that hold everywhere

1. **The simulation core never imports `dearpygui`.** The chain `cModel -> cBareBones -> cBlocks -> cCompiler -> cEngine` must run without a window, so that it can be tested and scripted from plain Python. Only GUI files (and `cBlockIcons.py`, which nothing in the core imports) may import Dear PyGui.
2. **Names are the interface.** Operators read and write variables by name through `model.variables`. Parameters have *labels* that already include the species (`delta_GFP`, `K_act_GFP_AHLin`), and these labels are what the sliders change.
3. **Fail loudly, never silently.** A block that cannot be simulated raises `NotImplementedError` and is never compiled as a silent zero. The engine catches the exception and shows the message in the status bar.
4. **SBML export is generated from the operator list.** Anything that adds to `step_list` must also be understood by `cSBML.model_equations()`, or exporting to SBML will fail (on purpose, with "unsupported operation").

### Setting up and checking that everything works

Follow the installation steps in `README.md`. Then run the tests from the root of the repository:

```bash
python -m pip install pytest
python -m pytest
```

They load the three example circuits and check that they give the reference numbers. To do the same by hand, run this from inside `app/`:

```python
from cCompiler import read_circuit_json
from cEngine import Engine

engine = Engine(read_circuit_json("examples/inducible_gfp.json"))
assert engine.error is None, engine.error
for _ in range(600):              # dt = 0.05 -> t = 30
    engine.step(0.05)
print(engine.value("GFP"), engine.value("AHLin"))   # 8.9264..., 4.0419...
```

To see exactly what a circuit compiles to, which is the most useful debugging tool we have, print the operator list:

```python
print(engine.model.repr_steps())
#   1  Const(0.0)
#   2  Get('k_AHLin')
#   3  Get('AHL')
#   ...
#  12  Set_der('AHL')
```

---

## 1. Adding an operator (the bare bones)

Add an operator when the equation you need cannot be written with the ones we already have (`Op_get`, `Op_const`, `Op_sum`, `Op_subs`, `Op_prod`, `Op_div`, `Op_pow`, `Op_sign`, `Op_exp`, `Op_step`, `Op_sin`, `Op_bind_eq`...). Before writing a new one, check whether the expression can be composed from the existing operators. For example, `k * exp(-t / tau)` in `ExtracellularSpec` needs no dedicated operator.

### 1.1 Write the class in `cBareBones.py`

An operator is a subclass of `Operator` with an `execute(self, stack)` method:

```python
class Op_log(Operator):
    """Pops x and pushes ln(x)."""
    def __init__(self, model):
        super().__init__(model)

    def execute(self, stack: list):
        stack.append(math.log(stack.pop()))
```

When an operator needs a parameter (for example a period or a threshold), store the **name** in `__init__` and read the **value** inside `execute`, as `Op_step` and `Op_sin` do:

```python
class Op_threshold(Operator):
    """Pops x and pushes 1 if x >= theta, else 0."""
    def __init__(self, model, theta: str):
        super().__init__(model)
        self.theta = theta                     # a parameter LABEL

    def execute(self, stack: list):
        x = stack.pop()
        theta = self.model.variables[self.theta].value   # read on every call
        stack.append(1.0 if x >= theta else 0.0)
```

Reading the value on every call is what lets the sliders on the results screen change the parameter while the simulation runs. If you store the number in `__init__`, the slider will move and nothing will happen.

### 1.2 Keep the stack balanced

Every operator has a fixed effect on the stack: binary operators pop two values and push one, unary operators pop one and push one, and `Op_get` pushes one. The whole term a block produces must leave **exactly one value** on the stack. If the stack is unbalanced, the compiler's dry run (`model.solve_dS()` inside `Engine.compile()`) fails with an `IndexError` or produces wrong sums later.

The current time is available as the variable `"t"` (`self.model.variables['t'].value`). The integrators set it correctly at every sub-step, so any time-dependent operator automatically sees the right time.

### 1.3 Teach the SBML exporter

Open `cSBML.py` and do the following:

1. Import the new operator in the `from cBareBones import (...)` line.
2. Add a branch to `model_equations()` that turns it into an expression tree, using the same pops and pushes as `execute`:

   ```python
   elif isinstance(op, Op_log):
       stack.append(("ln", stack.pop()))
   ```

3. If you introduced a new expression kind (here `"ln"`), add it to `to_infix()` (readable formula in the model notes) and to `evaluate()` (used by our checks). `_mathml()` writes any unknown kind as `<apply><kind/>...</apply>`, so use the MathML element name as the kind (`ln`, `min`, `max`, `abs`...).

If the operation has no SBML equivalent, it is better to let the export raise a clear error than to write a file that means something different.

### 1.4 Check it

* `print(model.repr_steps())` shows the new operator in place.
* Export the circuit to SBML and import it again. The board and the results should be the same.

---

## 2. Adding a block (a new model term)

A block is a reusable piece of biology: "this species is produced with a Hill function", "these two bind into a complex". To add one, you write one `BlockSpec` subclass in `cBlocks.py` and register it. The palette, the editor, the Environment tab, the diagnostics panel and the JSON format pick it up automatically.

We use a **first-order conversion** `A -> B` with rate `v = k * A` as the running example. It is small, and it shows the one idea that confuses people most: a block that writes into two derivatives at once.

### 2.1 The complete example

```python
class ConversionSpec(BlockSpec):
    key = "conversion"                 # stored in the .json: never rename it later
    label = "Conversion"               # title shown on the node
    hint = ("**Conversion**: first-order conversion of a species into another.\n\n"
            "`v = k · A`, `dA/dt -= v`, `dB/dt += v`")
    inputs = (Pin("substrate", "species"),)
    outputs = (Pin("product", "function"), Pin("deg", "degrad"))
    params = (Param("k", 0.5, 0.0, 10.0),)   # name, default, slider min, slider max
    species_field = "product"          # the block declares species B
    compartment = "internal"

    def targets(self, node):
        """The derivatives this block writes to, and with which role."""
        inc = node.get("incoming") or {}
        out = []
        if node.get("species_label"):
            out.append((node["species_label"], "product"))
        if inc.get("substrate"):
            out.append((inc["substrate"], "consume"))
        return out

    def compile(self, ctx):
        """Push ONE value: +v for the product, -v for the substrate."""
        m = ctx.model
        a = ctx.incoming.get("substrate")
        if not a:
            m.step_list.append(Op_const(model=m, value=0.0))
            return
        m.step_list.append(Op_get(model=m, name=ctx.label("k")))   # "k_B_A"
        m.step_list.append(Op_get(model=m, name=a))
        m.step_list.append(Op_prod(model=m))
        if ctx.role == "consume":
            m.step_list.append(Op_sign(model=m))
```

Then add it to the catalogue at the bottom of the file:

```python
BLOCK_CATALOG = [
    ProductionSpec(),
    ...
    ConversionSpec(),
    ProbeSpec(),
    CustomSpec(),
]
```

With A = 1 and k = 0.5, this block compiles to

```
  1  Get('k_B_A')
  2  Get('A')
  3  Prod()
  4  Sign()
  5  Set_der('A')
  6  Get('k_B_A')
  7  Get('A')
  8  Prod()
  9  Set_der('B')
```

and at t = 5 RK4 gives A = 0.08208500, against the exact value exp(-2.5) = 0.08208500.

### 2.2 What each attribute does

| Attribute | Meaning |
|---|---|
| `key` | Identifier saved in every `.json` file. Choose it once. Renaming it breaks old circuits. |
| `label` | Default node title (the user can rename the node). |
| `hint` | Markdown help shown in the editor, rendered by `cRichText.py`. Put the equation in it. |
| `inputs`, `outputs` | Tuples of `Pin(name, role)`. The role decides the pin colour and which links are allowed (see 2.3). |
| `params` | Tuples of `Param(name, default, min, max)`. `min` and `max` are the slider range. |
| `options` | Drop-downs: `Option(key, label, choices, default_index)`. |
| `species_field` | Label of the text field where the user names the species this block declares, or `None` if it declares none (Degradation, Probe). |
| `compartment` | `"internal"` (inside the cell) or `"external"` (medium). Used for diagnostics and the Environment tab. |
| `arrow` | `[source pin, None]` shows "A -> B" on the node. |
| `options_on_node`, `params_on_node` | Set to `False` to edit options or parameters only on the Environment tab (as Extracellular does). |
| `card_params` | Parameters also shown on the block's Environment card. |
| `PENDING` | Drop-down choices that exist but have no computation yet. The GUI warns about them. |
| `is_probe`, `is_custom` | Reserved for the Probe and Custom blocks. |

### 2.3 Pins and roles

The colour of a pin is its **role**, and the meaning of a link is always decided by the **destination** pin. The roles are listed in `PIN_ROLES`, and `LINK_RULES` says which output roles may connect to which input roles:

* `function`: an ordinary concentration output. It can feed `repress`, `activate`, `species` and `pass`.
* `degrad`: the `deg` output. It may only go into a Degradation block (`target`).
* `extra`: an extracellular species. It can additionally feed `extra` inputs (Cell entry).
* `species`: an input the block consumes or binds.
* `repress`, `activate`: Hill terminals of Production.

Reuse the existing roles whenever you can. If you create a new role, add it to both `PIN_ROLES` (with a colour) and `LINK_RULES`, otherwise nothing will be able to connect to it.

Almost every block that declares a species should also offer a `Pin("deg", "degrad")` output, so the user can attach a Degradation block to it.

### 2.4 Parameters and their labels

Inside `compile()`, never use the raw parameter name. Always ask for the label:

```python
ctx.label("k")       # -> "k_B_A", the name the model knows
ctx.p("k")           # -> 0.5, the current value (rarely needed)
```

The board builds labels as `<param>_<species>`, for example `delta_GFP`. When a parameter belongs to a **pair** of species (a Hill constant depends on both the regulated gene and the regulator), the board adds the partner species from a pin: `K_act_GFP_AHLin`. This mapping lives in `PARAM_PIN`, which exists twice and must be kept identical:

* `cGUI_BlackboardTab.py`: `BlackboardTab.PARAM_PIN`
* `cSBML.py`: `_PARAM_PIN`

```python
("conversion", "k"): "substrate",     # k_B_A instead of k_B
```

Labels are made unique across the whole board (two productions of A get `alfa_A_1` and `alfa_A_2`), so two blocks can never fight over one slider.

#### Showing only the parameters that matter

If some parameters only apply to one option or only when a pin is connected, override `_unneeded()`. Unneeded parameters are neither shown nor exported:

```python
def _unneeded(self, options, connected):
    # Km only for Michaelis-Menten with a substrate (from CatalysisSpec)
    if options.get("kinetics") == "mass action" or "substrate" not in connected:
        return {"Km"}
    return set()
```

### 2.5 `targets()` and roles: one block, several derivatives

By default a block writes one term into the derivative of the species it declares (role `"main"`). If it acts on more than one species, override `targets(node)` to return a list of `(species, role)` pairs. The compiler then calls `compile()` **once per pair**, with `ctx.target` set to the species and `ctx.role` set to the role.

This is how mass conservation works in the existing blocks:

* `CatalysisSpec`: `"product"` gains v, `"consume"` loses v.
* `BindingSpec` (kinetic): `"complex"` gains v, `"consume_1"` loses n1 * v, `"consume_2"` loses n2 * v.
* `MembraneSpec`: `"src"` loses v, `"dst"` gains v, and the extracellular side is scaled by `volRatio`.

`targets()` receives the exported node dict, and `compile()` receives a `BlockCtx`. Both must agree on which species is which. `MembraneSpec._ab()` is a good pattern: one helper that both methods call.

### 2.6 The `compile()` contract

* Push operators onto `ctx.model.step_list` so that **exactly one value** is left on the stack.
* Do **not** push `Op_sum` between your term and other blocks' terms, and do **not** push `Op_set_der`. The compiler does both, because it knows how many terms each species has.
* If the block cannot produce a term in the current wiring, push `Op_const(model=m, value=0.0)` (when the term is truly zero) or raise `NotImplementedError` with a message the user can act on (when the block cannot be simulated). Never return without pushing anything when the block appears in `targets()`.
* Drop-down strings are compared in `compile()`, so define each one once as a class constant (`SIMPLE = "Simple diffusion"`) and use the constant everywhere. A typo in a repeated string literal silently skips its branch.
* Read only what is in `ctx`: `ctx.incoming` (input pin to species), `ctx.outgoing`, `ctx.options`, `ctx.species`, `ctx.target`, `ctx.role`, `ctx.node`.

### 2.7 Optional hooks

* **`initial(node)`.** Return the initial concentration this block sets for its species, or `None`. Extracellular uses it for `ext0`. Values from several blocks declaring the same species are added together.
* **`equilibrium(node)` and `compile_equilibrium(model, eq)`.** These are for rapid-equilibrium processes that are solved algebraically instead of integrated. Only `BindingSpec` uses them today: the reactants are integrated as totals (`A_tot`), and `Op_bind_eq` computes the free forms and the complex at the start of each evaluation. Read the comments in `cCompiler.py` (section "RAPID EQUILIBRIUM") and `Op_bind_eq` before touching this. The constraint "one species in at most one rapid equilibrium" is enforced in `check_equilibria()`.

### 2.8 Everything else a block can plug into

These are optional, but a block feels finished when it has them:

| File | What to add |
|---|---|
| `cBlockIcons.py` | `paint_<key>(parent, flags)` drawing in an `ICON_W x ICON_H` canvas, registered in `ICON_PAINTERS`. Call `dpg.draw_*` through the module global, because the results screen swaps it for a scaled pen. |
| `cCompiler.py` | An abbreviation in `PROBE_ABBR`, so probes on the block get names like `probe_conv_B`. |
| `cSBML.py` | `_MAIN_OUT` (the output pin that carries the declared species) and `_DECLARER_ORDER`. |
| `cSBML.py` (`_SBMLImporter`) | Pattern matching so that SBML files from other tools (COPASI...) are rebuilt with your block. Without it, foreign files fall back to existing blocks or list the term in the import warnings. Exporting your block, and re-importing our own SBML files, works without any change because the board travels in the annotation. |
| `docs/guide.md` | A short paragraph and, ideally, a picture in `docs/img/`. |
| `examples/` | A small circuit that uses the block. |
| `tests/test_smoke.py` (root of the repository) | A line in `REFERENCE` for that circuit, with a species and its value at t = 30, so the tests check it from then on. |

### 2.9 Check it

1. Build a graph by hand (no GUI needed) and look at the operators:

   ```python
   from cCompiler import normalize_graph
   from cEngine import Engine

   graph = normalize_graph({
       "nodes": [{"id": 1, "key": "conversion", "name": "B", "species_label": "B",
                  "params": {"k": {"value": 0.5, "label": "k_B_A"}},
                  "incoming": {"substrate": "A"}}],
       "species": ["A", "B"],
       "initials": {"A": 1.0},
   })
   engine = Engine(graph)
   assert engine.error is None, engine.error
   print(engine.model.repr_steps())
   ```

2. Compare against a case you can solve on paper (exponential decay, a steady state, conservation of A + B).
3. Open the GUI, place the block, wire every pin, move every option and slider, and check the diagnostics panel.
4. Export to JSON and to SBML, and import both again.
5. Run `python -m pytest` from the root of the repository. The example circuits must still give the same results.

---

## 3. Adding an integrator

The integrators are methods of `Model` in `cModel.py`. They only need four things from the model:

* `self.state_var_dict`: the state variables, each with `.value`, `.derivative` and `.new_value`;
* `self.solve_dS()`: evaluates the right-hand side and fills every `.derivative`;
* `self.time.value`: the time the operators will see during the next `solve_dS()`;
* `self._t0(dt)`: the time at the start of the step.

### 3.1 The contract

An integrator advances the state from `t0` to `t0 + dt`:

1. Save the starting values (`self.copy_dict(self.state_var_dict, 'value')`).
2. For each stage, set `self.time.value` to the stage time **before** calling `solve_dS()`. Time-dependent supplies (`Op_step`, `Op_sin`, ramps, decaying doses) read `t`, so a wrong stage time gives subtly wrong results that only show up with pulses.
3. You may overwrite `.value` with intermediate states between stages, as RK4 does.
4. At the end, write the result into **`.new_value`**, not into `.value`. `execute_step()` then commits every `new_value` (`click_vars()`), advances the step counter and refreshes the probes and algebraic variables.

### 3.2 Example: Heun's method (RK2)

```python
def Heun(self, dt: float):
    """Heun / improved Euler: two evaluations, second order."""
    t0 = self._t0(dt)
    work = self.copy_dict(self.state_var_dict, 'value')

    self.time.value = t0
    self.solve_dS()
    k1 = self.copy_dict(self.state_var_dict, 'derivative')
    for key, var in self.state_var_dict.items():
        var.value = work[key] + dt * k1[key]          # predictor

    self.time.value = t0 + dt
    self.solve_dS()
    for key, var in self.state_var_dict.items():      # corrector
        var.new_value = work[key] + dt / 2 * (k1[key] + var.derivative)
```

Register it in `execute_solver()`:

```python
def execute_solver(self, solver: str, dt: float):
    if solver == 'Euler':
        self.Euler(dt)
    if solver == 'RK4':
        self.RK4(dt)
    if solver == 'Heun':
        self.Heun(dt)
```

Be aware that `execute_solver()` does nothing for an unknown name. The step then commits no new values and the simulation simply freezes. If you are in this function anyway, consider making it raise a `ValueError` for unknown solvers.

### 3.3 Make it selectable in the GUI

The solver name is a plain string that travels in the circuit's `"sim"` settings. It is currently listed in a few places, and all of them need the new name:

| File | What to change |
|---|---|
| `cGUI_AnimationTab.py` | `SOLVERS = ("RK4", "Euler")` and the help text of the method radio buttons. |
| `cGUI_result.py` | `apply_sim_settings()`, which accepts only `("RK4", "Euler")` and falls back to RK4 otherwise. |
| `cGUI_BlackboardTab.py` | The step-size warnings (currently "Euler with a large `dt`"), if your method has its own stability limits. |
| `cCompiler.py` | The comment next to `DEFAULT_SIM["solver"]`. |

The cleanest fix is to import `SOLVERS` from one place instead of repeating the tuple. You are welcome to do that in the same change.

### 3.4 Fixed step only (for now)

The whole program assumes a **fixed** `dt`: the model's time is `step_count * dt`, the runner owes model time in multiples of `dt`, and the plots sample once per step. An adaptive method (RK45, Dormand-Prince) can still be used internally, by taking several sub-steps inside one `dt` and writing the final state into `new_value`. Making the outer step itself adaptive needs changes in `Model._t0`, `Model.execute_step` and `SimRunner`. Please open an issue to discuss it before starting.

Implicit methods for stiff systems are welcome too. They only need `solve_dS()` to evaluate the right-hand side at chosen states, which is exactly what the explicit methods already do.

### 3.5 Check it

Run the reference circuit with every solver and a small `dt`. All of them must agree, and the error should shrink at the expected order when you halve `dt`:

```python
for solver in ("RK4", "Heun", "Euler"):
    engine = Engine(read_circuit_json("examples/inducible_gfp.json"), solver=solver)
    for _ in range(600):
        engine.step(0.05)
    print(solver, engine.value("GFP"))
# RK4   8.926481...
# Heun  8.926489...
# Euler 8.929495...
```

Also test a circuit with a pulse supply (to check the stage times) and one with a rapid-equilibrium binding (to check that algebraic variables are refreshed correctly). Finally, run `python -m pytest`: a new integrator must not change the RK4 results.

---

## 4. Other changes

* **The JSON format.** If you change the circuit file format in a way old readers cannot handle, increase `GRAPH_FORMAT_VERSION` in `cCompiler.py`, and make `normalize_graph()` fill in defaults so that old files keep loading.
* **Colours and fonts.** Every colour lives in `cStyle.py`, including the pin colours of `cBlocks` and the icon colours. To create a new theme, copy one of the theme dicts and add it to `THEMES`.
* **The user guide.** `docs/guide.md` is plain Markdown rendered inside the app. Edit it freely, and put pictures in `docs/img/`.
* **Results that change on purpose.** If a fix or a new equation changes what the example circuits give, the tests will fail. Check that the new numbers are right, update `REFERENCE` in `tests/test_smoke.py`, and say in `CHANGELOG.md` that the results change.

## 5. Code style

* Python 3.10 or newer, and the standard library wherever possible. The only dependency of the app is `dearpygui`, pinned in `requirements.txt`. Adding a dependency needs a good reason. `pytest` is only needed to run the tests.
* Every module starts with a docstring that says what it is for and how it connects to the others. Please keep it up to date when you change the module's role.
* Comments explain **why**, not what. If a line exists because of a bug or a numerical subtlety, say so next to it (see `solve_complex()` in `cBareBones.py`).
* Code, comments, hints and the guide are written in English, so that teams from any country can use them.
* Keep the core headless (rule 1 above). If you need something from the GUI in a block, pass it through the graph dict instead.

## 6. Submitting a change

1. Create a branch from `main` with a short description as its name (`block-conversion`, `solver-heun`).
2. Keep each pull request to one topic: one block, one operator, or one integrator.
3. Run the checks of the relevant section above, and say in the pull request which ones you ran.
4. Add an entry under **[Unreleased]** in `CHANGELOG.md`, in the right category (Added, Changed, Fixed, Removed). Write it for the people who use the app: what changes for them, not which function changed.
5. If you added a block or a solver, update the feature list in `README.md` and, where it helps, `docs/guide.md`.

The tests run automatically on Windows, Linux and macOS for every push and pull request (the **Tests** workflow, in the **Actions** tab on GitHub). A pull request is merged only when all three pass.

If you are unsure whether an idea fits the project, open an issue first and we will be happy to talk it through. Keep in mind that the program is aimed at students exploring circuits; parameter optimisation is outside its scope.

You can reach us through our [team wiki](https://2026.igem.wiki/upf-barcelona/index.html).

## 7. Publishing a release

Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html), `MAJOR.MINOR.PATCH`:

* **PATCH** (1.1.0 -> 1.1.1): bug fixes only.
* **MINOR** (1.1.1 -> 1.2.0): new features that keep old circuits working.
* **MAJOR** (1.2.0 -> 2.0.0): a change that breaks something, such as the circuit file format.

To publish version 1.2.0:

1. In `app/app.json`, set `"version"` to `"1.2.0"`. Leave `"min_launcher"` as it is unless the dependencies in `requirements.txt` change.
2. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [1.2.0] - YYYY-MM-DD` with today's date, add a new empty `## [Unreleased]` above it, and update the links at the end of the file.
3. Commit and push, then create and push the tag:

   ```bash
   git tag v1.2.0
   git push origin v1.2.0
   ```

The tag starts the **Release app** workflow (`.github/workflows/release-app.yml`), which:

1. checks that the tag matches the version in `app/app.json`, and stops if it does not;
2. runs the tests on Windows, Linux and macOS;
3. packages `app/` with `scripts/make_release.py` into `RK4-app-1.2.0.zip` and a `manifest.json` with its version and SHA-256;
4. takes the release notes from the `[1.2.0]` section of `CHANGELOG.md`, and stops if there is none;
5. publishes a GitHub Release with both files, marked as the latest.

If the workflow stops before publishing, fix the problem, commit, and move the tag to the new commit:

```bash
git tag -d v1.2.0
git push origin :refs/tags/v1.2.0
git tag v1.2.0
git push origin v1.2.0
```

Once a release is published, never move or reuse its tag. To fix something in it, publish a new PATCH version instead.

To check the package before tagging, run `python scripts/make_release.py` locally: it writes the same zip and manifest into `dist/`, which git ignores.