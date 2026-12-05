import math

from cModel import Model
from cCompiler import compile_graph
from cBareBones import *


class Engine:
    """A compiled circuit, ready to advance dt by dt.

    No circuit error may crash the app: if compiling fails (a block that
    cannot be simulated yet, a missing parameter) or a step fails (division
    by zero, divergence), the engine stays "dead" with the message in
    `self.error`, which the results screen shows in its status bar.
    `reset()` brings it back.
    """
    m: Model
    graph: dict
    solver: str
    error: str
    substeps: float

    def __init__(self, graph, solver='RK4'):
        self.graph = graph
        self.solver = solver
        self.substeps = 1
        self.error = None
        self.model = self._empty_model()
        self.compile()

    @staticmethod
    def _empty_model():
        """An empty model that can still be queried (t, steps)."""
        model = Model()
        model.variables = {'t': model.time}
        return model

    def compile(self):
        self.error = None
        model = Model()
        try:
            compile_graph(self.graph, model,
                combine=lambda m: m.step_list.append(Op_sum(model=m)),
                finish=lambda m, sp: m.step_list.append(Op_set_der(model=m, name=sp)),
                probe=lambda m, n: m.step_list.append(Op_probe(model=m, name=n)))
            # Dry run: an unknown name (KeyError) or a broken stack shows up
            # now instead of on the first Play.
            model.solve_dS()
        except NotImplementedError as exc:
            self.model = self._empty_model()
            self.error = str(exc)
            return
        except Exception as exc:
            self.model = self._empty_model()
            self.error = f"compile failed: {type(exc).__name__}: {exc}"
            return
        self.model = model

    def step(self, dt):
        if self.error is not None:
            return False                 # already dead: needs reset()
        try:
            self.model.execute_step(dt=dt, solver=self.solver)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            return False
        bad = [k for k, v in self.model.state_var_dict.items() if not math.isfinite(v.value)]
        if bad:
            self.error = f"diverged: {', '.join(bad)}"
            return False
        return True

    def reset(self):
        self.compile()

    def set_param(self, label, value):
        p = self.model.params_dict.get(label)
        if p is not None:
            p.value = float(value)

    def series_names(self):
        m = self.model
        # Algebraic variables first (free forms and complexes of a rapid
        # equilibrium): they carry the species names users look for. The
        # totals (A_tot) come after.
        return (list(m.algebraic_dict) + list(m.state_var_dict)
                + list(m.probes_dict))

    # ------------------------------------------------------------------
    # READINGS
    # ------------------------------------------------------------------

    @property
    def t(self):     return self.model.time.value

    @property
    def steps(self): return self.model.step_count

    @property
    def variables(self): return self.model.variables

    def has(self, name):
        return name in self.model.variables

    def value(self, name):
        """Current value of `name`, or None if the circuit no longer has it."""
        v = self.model.variables.get(name)
        return None if v is None else v.value
