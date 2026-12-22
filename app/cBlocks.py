"""Blocks of the circuit designer.

Three families of classes live here:

  BlockSpec  - a block TYPE (Production, Degradation, ...): pins,
               parameters, options and how it compiles. One instance per
               type, collected in BLOCKS.
  Block      - one block PLACED on the board: species name, parameter
               values, chosen options, collapsed or not.
  BlockCtx   - what BlockSpec.compile() receives (built by
               cCompiler.node_context()).

Adding a block type means adding a BlockSpec subclass here and registering
it in BLOCK_CATALOG; the palette and the editor pick it up automatically.
Its icon goes in cBlockIcons.py.

This module must NOT import dearpygui: the chain cBlocks -> cCompiler ->
cEngine has to run without a window (tests, batch simulations).

Hints are Markdown (rendered by cRichText).
"""

from typing import NamedTuple

from cModel import *
from cBareBones import *

# ======================================================================
# BUILDING BLOCKS
# ======================================================================
# NamedTuples so they unpack (`for pin, role in spec.inputs`) and also
# have attribute access.

class Pin(NamedTuple):
    name: str
    role: str


class Param(NamedTuple):
    name: str
    default: float
    min: float
    max: float


class Option(NamedTuple):
    key: str
    label: str
    choices: list
    default: int


# ======================================================================
# COMPILE CONTEXT
# ======================================================================
class BlockCtx(NamedTuple):
    """Everything a `BlockSpec.compile()` may need.

      model     - the model whose step_list receives the operators
      species   - species this term belongs to (None if not wired)
      params    - {label: value} with the species already resolved: {"delta_A": 0.1}
      raw       - {raw name: value}: {"delta": 0.1}
      labels    - {raw name: label}, the bridge between the two above
      incoming  - {input pin: species arriving}, e.g. incoming["repression"] -> "R"
      outgoing  - {output pin: species leaving}
      options   - {key: choice} of the node's drop-downs
      eq        - free expression (Custom block only)
      node      - the whole exported node dict
      target    - derivative being written (blocks with several terms)
      role      - which of the block's terms is being compiled
    """

    model: object
    species: str
    params: dict
    raw: dict
    labels: dict
    incoming: dict
    outgoing: dict
    options: dict
    eq: str = ""
    node: dict = None
    target: str = None
    role: str = "main"

    @property
    def connected(self):
        """Names of the input pins that have a link."""
        return set(self.incoming)

    def p(self, name, default=0.0):
        """Parameter value by raw name: ctx.p("delta")."""
        return self.raw.get(name, default)

    def label(self, name):
        """Parameter label by raw name: ctx.label("delta") -> "delta_A"."""
        return self.labels.get(name, name)


# --- PIN ROLES ---------------------------------------------------------
# The colour tells the ROLE of a pin. The meaning of a link (consume vs.
# influence) is always decided by the DESTINATION pin.
PIN_ROLES = {
    "function": (232, 186, 68),    # amber - concentration, for anything but degradation
    "degrad":   (86, 190, 118),    # green - concentration, only into Degradation
    "extra":    (94, 196, 214),    # cyan  - extracellular species
    "repress":  (216, 84, 84),     # red   - Hill repression terminal
    "activate": (86, 190, 118),    # green - Hill activation terminal
    "species":  (86, 132, 224),    # blue  - species the block consumes or binds
    "target":   (86, 190, 118),    # green - the only pin accepting a 'degrad'
    "pass":     (150, 158, 178),   # grey  - passes through unchanged
}

# What can connect to what: output role -> accepted input roles.
LINK_RULES = {
    "degrad":   {"target"},
    "function": {"repress", "activate", "species", "pass"},
    "extra":    {"species", "extra", "repress", "activate", "pass"},
    "pass":     {"repress", "activate", "species", "pass"},
}


# ======================================================================
# BLOCK TYPE
# ======================================================================
class BlockSpec:
    """Description of a block type. One instance per type."""

    key = ""
    label = ""
    hint = ""
    inputs = ()
    outputs = ()
    params = ()
    options = ()
    species_field = None      # label of the field that names the species
    compartment = None        # "internal" / "external"
    arrow = None              # [source pin, None] -> shows "A -> B" on the node
    is_probe = False          # read-only marker
    is_custom = False         # has a free-text expression
    # Set to False to edit options/params only on the Environment tab
    options_on_node = True
    params_on_node = True
    # Parameters that are also editable on the Environment card
    card_params = ()
    # Drop-down choices without a computation yet (the GUI warns about them)
    PENDING = ()

    # --- Queries -----------------------------------------------------
    def initial(self, node):
        """Initial concentration of the declared species, or None (zero).

        `node` is the exported dict, so populate_model can call this
        without any DPG item.
        """
        return None

    def pin_role(self, alias, slug):
        """Role of the pin a DPG attribute alias belongs to."""
        for pin, role in tuple(self.inputs) + tuple(self.outputs):
            if alias.endswith(f"_in_{slug(pin)}") or alias.endswith(f"_out_{slug(pin)}"):
                return role
        return None

    def param_range(self, pname):
        for p in self.params:
            if p.name == pname:
                return (p.min, p.max)
        return (0.0, 10.0)

    def needed_params(self, options, connected):
        """Parameters that really enter the equation, given the chosen
        options and the connected input pins. The others are neither shown
        nor exported."""
        drop = self._unneeded(options or {}, set(connected or ()))
        return [p.name for p in self.params if p.name not in drop]

    def _unneeded(self, options, connected):
        return set()

    def instantiate(self, index, node_tag):
        """Create the block placed on the board."""
        return Block(self, index, node_tag)

    # --- compile -----------------------------------------------------
    def compile(self, ctx):
        # A block without a computation must fail loudly, never compile as
        # a silent zero. The Engine catches this and shows it.
        raise NotImplementedError(
            f"The '{self.label}' block cannot be simulated yet.")

    def targets(self, node):
        """[(species, role)]: the derivatives this block contributes to."""
        sp = node.get("species_label")
        return [(sp, "main")] if sp else []

    # --- rapid equilibrium -------------------------------------------
    def equilibrium(self, node):
        """Rapid-equilibrium binding declared by this node, or None:

            {"complex": C, "reactants": [(species, label of its n)], "kd": label}

        Only the Binding block in rapid-equilibrium mode returns one.
        """
        return None

    def compile_equilibrium(self, model, eq):
        """Push the operator that solves this equilibrium (Op_bind_eq)."""
        raise NotImplementedError(
            f"The '{self.label}' block has no rapid-equilibrium form.")


# ======================================================================
# BLOCK TYPES
# ======================================================================
class ProductionSpec(BlockSpec):
    key = "production"
    label = "Production"
    hint = ("**Production**: synthesis of a species.\n"
            "- No terminal wired: constant rate `alfa`.\n"
            "- Repressor and/or activator wired: maximum rate `beta` times "
            "one Hill factor per terminal.\n\n"
            "`dX/dt += beta · H_rep · H_act`")
    inputs = (Pin("repression", "repress"), Pin("activation", "activate"))
    outputs = (Pin("function", "function"), Pin("deg", "degrad"))
    params = (Param("beta", 1.0, 0.0, 10.0),Param("alfa", 1.0, 0.0, 10.0),
              Param("K_rep", 1.0, 0.01, 20.0), Param("n_rep", 2.0, 1.0, 4.0),
              Param("K_act", 1.0, 0.01, 20.0), Param("n_act", 2.0, 1.0, 4.0))
    species_field = "produces"
    compartment = "internal"

    def _unneeded(self, options, connected):
        rep, act = "repression" in connected, "activation" in connected
        if not rep and not act:
            return {"beta", "K_act", "n_act", "K_rep", "n_rep"}
        drop = {"alfa"}
        if not rep:
            drop |= {"K_rep", "n_rep"}
        if not act:
            drop |= {"K_act", "n_act"}
        return drop

    @staticmethod
    def _hill(m, x, K, n, repress):
        """Push one Hill factor:
            repression  K^n / (K^n + x^n)
            activation  x^n / (K^n + x^n)"""
        m.step_list.append(Op_get(model=m, name=K if repress else x))   # numerator
        m.step_list.append(Op_get(model=m, name=n))
        m.step_list.append(Op_pow(model=m))
        m.step_list.append(Op_get(model=m, name=x))                     # denominator
        m.step_list.append(Op_get(model=m, name=n))
        m.step_list.append(Op_pow(model=m))
        m.step_list.append(Op_get(model=m, name=K))
        m.step_list.append(Op_get(model=m, name=n))
        m.step_list.append(Op_pow(model=m))
        m.step_list.append(Op_sum(model=m))
        m.step_list.append(Op_div(model=m))

    def compile(self, ctx):
        m = ctx.model
        rep = ctx.incoming.get("repression")
        act = ctx.incoming.get("activation")

        if not rep and not act:
            m.step_list.append(Op_get(model=m, name=ctx.label("alfa")))
            return

        # beta * H_rep * H_act (beta multiplies once, whatever is wired)
        m.step_list.append(Op_get(model=m, name=ctx.label("beta")))
        if rep:
            self._hill(m, rep, ctx.label("K_rep"), ctx.label("n_rep"), True)
            m.step_list.append(Op_prod(model=m))
        if act:
            self._hill(m, act, ctx.label("K_act"), ctx.label("n_act"), False)
            m.step_list.append(Op_prod(model=m))


class DegradationSpec(BlockSpec):
    key = "degradation"
    label = "Degradation"
    hint = ("**Degradation**: first-order decay of the species wired to it.\n\n"
            "`dX/dt -= delta · X`\n\n"
            "If the free and the bound form decay at different rates, give "
            "each one its own block.")
    inputs = (Pin("target", "target"),)
    outputs = ()
    params = (Param("delta", 0.1, 0.0, 5.0),)

    def compile(self, ctx):
        m = ctx.model
        m.step_list.append(Op_get(model=m, name=ctx.label("delta")))  # "delta_A"
        m.step_list.append(Op_get(model=m, name=ctx.species))         # "A"
        m.step_list.append(Op_prod(model=m))
        m.step_list.append(Op_sign(model=m))


class BindingSpec(BlockSpec):
    key = "binding"
    label = "Complex formation"
    hint = ("**Complex formation**: `n1 A + n2 B <-> C`. Leave species 2 "
            "empty for a homomultimer (`n1 A <-> C`).\n"
            "- **Rapid equilibrium**: binding is much faster than the rest. "
            "Solved at every step from `KD = A^n1 · B^n2 / C`. The initial "
            "values of A and B are *totals*.\n"
            "- **Kinetic**: C is integrated, "
            "`v = kon · A^n1 · B^n2 - koff · C`.\n\n"
            "A species can be in only one rapid-equilibrium binding.")
    inputs = (Pin("species 1", "species"), Pin("species 2", "species"))
    outputs = (Pin("complex", "function"), Pin("deg", "degrad"))
    params = (Param("n1", 1.0, 1.0, 6.0), Param("n2", 1.0, 1.0, 6.0),
              Param("KD", 1.0, 0.0001, 100.0),
              Param("kon", 1.0, 0.0, 50.0), Param("koff", 0.1, 0.0, 50.0))
    species_field = "complex"
    KINETIC = "kinetic"
    RAPID = "rapid equilibrium"
    options = (Option("mode", "mode", [RAPID, KINETIC], 0),)
    card_params = ("n1", "n2")
    compartment = "internal"

    def _is_kinetic(self, options):
        return (options or {}).get("mode") == self.KINETIC

    def _unneeded(self, options, connected):
        # Rapid: KD. Kinetic: kon and koff (KD = koff/kon). n2 only with a
        # second reactant.
        drop = {"KD"} if self._is_kinetic(options) else {"kon", "koff"}
        if "species 2" not in connected:
            drop.add("n2")
        return drop

    def targets(self, node):
        # In rapid equilibrium there is no term: C is algebraic and the
        # reactants are integrated as totals (see equilibrium()).
        if not self._is_kinetic(node.get("options")):
            return []
        inc = node.get("incoming") or {}
        out = []
        if node.get("species_label"):
            out.append((node["species_label"], "complex"))
        if inc.get("species 1"):
            out.append((inc["species 1"], "consume_1"))
        if inc.get("species 2"):
            out.append((inc["species 2"], "consume_2"))
        return out

    def equilibrium(self, node):
        if self._is_kinetic(node.get("options")):
            return None
        c = node.get("species_label")
        if not c:
            return None
        inc = node.get("incoming") or {}
        labels = node.get("param_labels") or {}
        reactants = []
        for pin, n in (("species 1", "n1"), ("species 2", "n2")):
            sp = inc.get(pin)
            if sp:
                reactants.append((sp, labels.get(n, n)))
        return {"complex": c, "reactants": reactants,
                "kd": labels.get("KD", "KD")}

    def compile_equilibrium(self, model, eq):
        (a, n1), *rest = eq["reactants"]
        b, n2 = rest[0] if rest else (None, None)
        model.step_list.append(Op_bind_eq(
            model=model,
            a=a, a_tot=eq["totals"][a],
            b=b, b_tot=eq["totals"].get(b) if b else None,
            c=eq["complex"], n1=n1, n2=n2, kd=eq["kd"]))

    def compile(self, ctx):
        """Kinetic mode (mass action):

            v = kon * A^n1 * B^n2 - koff * C
            d[C]/dt += v,   d[A]/dt -= n1 * v,   d[B]/dt -= n2 * v

        The role tells which of the three terms to push. A single reactant
        (homomultimer) simply has no B factor.
        """
        m = ctx.model
        inc = ctx.incoming or {}
        a, b, c = inc.get("species 1"), inc.get("species 2"), ctx.species

        # --- formation ---
        m.step_list.append(Op_get(model=m, name=ctx.label("kon")))
        for sp, n in ((a, "n1"), (b, "n2")):
            if sp:
                m.step_list.append(Op_get(model=m, name=sp))
                m.step_list.append(Op_get(model=m, name=ctx.label(n)))
                m.step_list.append(Op_pow(model=m))
                m.step_list.append(Op_prod(model=m))
        # --- dissociation ---
        if c:
            m.step_list.append(Op_get(model=m, name=ctx.label("koff")))
            m.step_list.append(Op_get(model=m, name=c))
            m.step_list.append(Op_prod(model=m))
            m.step_list.append(Op_sign(model=m))
            m.step_list.append(Op_sum(model=m))

        # --- reactants lose n * v ---
        if ctx.role in ("consume_1", "consume_2"):
            n = "n1" if ctx.role == "consume_1" else "n2"
            m.step_list.append(Op_get(model=m, name=ctx.label(n)))
            m.step_list.append(Op_prod(model=m))
            m.step_list.append(Op_sign(model=m))


class CatalysisSpec(BlockSpec):
    key = "catalysis"
    label = "Catalysis"
    hint = ("**Catalysis**: rate proportional to the enzyme.\n"
            "- Michaelis-Menten: `v = kcat · E · S / (Km + S)`\n"
            "- Mass action: `v = kcat · E · S`\n"
            "- No substrate wired: `v = kcat · E`\n\n"
            "The substrate is consumed; the enzyme is not.")
    inputs = (Pin("enzyme", "species"), Pin("substrate", "species"))
    outputs = (Pin("product", "function"), Pin("deg", "degrad"))
    params = (Param("kcat", 1.0, 0.0, 20.0), Param("Km", 1.0, 0.01, 20.0))
    species_field = "product"
    options = (Option("kinetics", "kinetics", ["Michaelis-Menten", "mass action"], 0),)
    compartment = "internal"

    def _unneeded(self, options, connected):
        # Km only for Michaelis-Menten with a substrate
        if options.get("kinetics") == "mass action" or "substrate" not in connected:
            return {"Km"}
        return set()

    def targets(self, node):
        inc = node.get("incoming") or {}
        out = []
        if node.get("species_label"):
            out.append((node["species_label"], "product"))
        if inc.get("substrate"):
            out.append((inc["substrate"], "consume"))
        return out

    def compile(self, ctx):
        """v = kcat * E * f(S); the product gains v, the substrate loses v."""
        m = ctx.model
        inc = ctx.incoming or {}
        e = inc.get("enzyme")
        s = inc.get("substrate")
        mode = (ctx.options or {}).get("kinetics", "Michaelis-Menten")

        # --- kcat * E ---
        m.step_list.append(Op_get(model=m, name=ctx.label("kcat")))
        if e:
            m.step_list.append(Op_get(model=m, name=e))
            m.step_list.append(Op_prod(model=m))

        # --- substrate factor ---
        if s:
            if mode == "mass action":
                # * S
                m.step_list.append(Op_get(model=m, name=s))
                m.step_list.append(Op_prod(model=m))
            else:
                # * S / (Km + S)
                m.step_list.append(Op_get(model=m, name=s))
                m.step_list.append(Op_get(model=m, name=ctx.label("Km")))
                m.step_list.append(Op_get(model=m, name=s))
                m.step_list.append(Op_sum(model=m))
                m.step_list.append(Op_div(model=m))
                m.step_list.append(Op_prod(model=m))

        if ctx.role == "consume":
            m.step_list.append(Op_sign(model=m))


class ExtracellularSpec(BlockSpec):
    """A species in the medium and how it is supplied.

    ext0 is the initial condition (returned by `initial()`); the input mode
    adds a time-dependent term to d[S]/dt. Each mode uses its own set of
    parameters (USES), so only the relevant ones are shown.
    """

    key = "extracellular"
    label = "Extracellular species"

    # Drop-down strings, defined once: a mistyped comparison would silently
    # skip its branch.
    INPUT = "input"
    BOLUS = "Bolus at t=0"
    CONSTANT = "Constant infusion"
    PULSE = "Pulse window"
    RAMP = "Linear ramp"
    SINE = "Sinusoid"
    DECAY = "Decaying dose"

    # D (diffusion) and ext0 apply to every mode
    ALWAYS = {"D", "ext0"}
    USES = {
        BOLUS:    set(),
        CONSTANT: {"k"},
        PULSE:    {"k", "t_on", "t_off"},
        RAMP:     {"k"},
        SINE:     {"k", "T_period", "sin_range"},
        DECAY:    {"k", "tau"},
    }

    hint = ("**Extracellular species**: a molecule in the medium.\n\n"
            "`ext0` is the amount at t = 0. The *input* mode, chosen on the "
            "**Environment** tab, adds more later:\n"
            "- **Bolus**: nothing added.\n"
            "- **Constant**: `+k`\n"
            "- **Pulse**: `+k` between `t_on` and `t_off`\n"
            "- **Ramp**: `+k · t`\n"
            "- **Sinusoid**: `+k · (1 + sin(2 pi t / T_period)) / sin_range`\n"
            "- **Decaying dose**: `+k · exp(-t / tau)`\n\n"
            "Wire it to a Hill terminal, or to **Cell entry** to get inside. "
            "`D` is kept for the future 2D plate and does not affect the "
            "single-cell run.")

    inputs = ()
    outputs = (Pin("species", "extra"), Pin("deg", "degrad"))
    params = (Param("D", 0.2, 0.0, 2.0),
              Param("ext0", 1.0, 0.0, 20.0),
              Param("k", 1.0, 0.0, 2.0),
              Param("t_on", 1.0, 0.0, 20.0),
              Param("t_off", 1.0, 0.0, 20.0),
              Param("T_period", 5.0, 0.01, 100.0),
              Param("sin_range", 1.0, 1, 10.0),
              Param("tau", 5.0, 0.01, 100.0),
              )
    species_field = "species"
    compartment = "external"
    # Default: pulse window (what saved circuits without a choice used)
    options = (Option(INPUT, "input",
                      [BOLUS, CONSTANT, PULSE, RAMP, SINE, DECAY], 2),)
    # The supply is part of the experiment, not of the topology: it is
    # chosen and tuned on the Environment tab only.
    options_on_node = False
    params_on_node = False

    def _mode(self, options):
        return (options or {}).get(self.INPUT, self.PULSE)

    def _unneeded(self, options, connected):
        used = self.ALWAYS | self.USES.get(self._mode(options), set())
        return {p.name for p in self.params} - used

    def initial(self, node):
        """ext0: what is already in the medium at t = 0."""
        meta = (node.get("params") or {}).get("ext0")
        if not isinstance(meta, dict):
            return None
        try:
            return float(meta.get("value"))
        except (TypeError, ValueError):
            return None

    def compile(self, ctx):
        """Push the supply term of d[S]/dt (exactly one value)."""
        m = ctx.model
        mode = self._mode(ctx.options)
        k = ctx.label("k")

        if mode == self.BOLUS:
            # Nothing is added; the zero keeps the stack balanced
            m.step_list.append(Op_const(model=m, value=0.0))

        elif mode == self.CONSTANT:
            m.step_list.append(Op_get(model=m, name=k))

        elif mode == self.PULSE:
            m.step_list.append(Op_get(model=m, name=k))
            m.step_list.append(Op_step(model=m, t_on=ctx.label("t_on"),
                                       t_off=ctx.label("t_off")))
            m.step_list.append(Op_prod(model=m))

        elif mode == self.RAMP:
            m.step_list.append(Op_get(model=m, name=k))
            m.step_list.append(Op_get(model=m, name="t"))
            m.step_list.append(Op_prod(model=m))

        elif mode == self.SINE:
            m.step_list.append(Op_get(model=m, name=k))
            m.step_list.append(Op_sin(model=m, T_period=ctx.label("T_period"),
                                      sin_range=ctx.label("sin_range")))
            m.step_list.append(Op_prod(model=m))

        elif mode == self.DECAY:
            # k * exp(-t / tau)
            m.step_list.append(Op_get(model=m, name=k))
            m.step_list.append(Op_get(model=m, name="t"))
            m.step_list.append(Op_get(model=m, name=ctx.label("tau")))
            m.step_list.append(Op_div(model=m))
            m.step_list.append(Op_sign(model=m))
            m.step_list.append(Op_exp(model=m))
            m.step_list.append(Op_prod(model=m))

        else:
            raise NotImplementedError(
                f"Unknown input mode '{mode}' in '{ctx.node.get('label') if ctx.node else self.label}'.")


class MembraneSpec(BlockSpec):
    """Shared base of Cell entry and Export.

    Both move species A (arriving through the input pin) into species B
    (declared by the block):

        Cell entry:  A = external,  B = internal
        Export:      A = internal,  B = external

    Every formula gives `v`, the flux from A to B (negative if the gradient
    goes the other way). Then two independent rules:
        - the source loses v, the destination gains v
        - the EXTRACELLULAR species is scaled by volRatio
    `into` says which side is the extracellular one.
    """

    # Drop-down strings, defined once
    TRANSPORT = "transport"
    SIMPLE = "Simple diffusion"
    FACILITATED = "Facilitated diffusion"
    ACTIVE = "Active transport"

    into = True
    inputs = ()          # abstract: each subclass defines its pin

    params = (
        Param("k", 0.5, 0.0, 10.0),            # simple diffusion
        Param("Vmax", 1.0, 0.0, 10.0),         # facilitated / active
        Param("K_out", 1.0, 0.01, 20.0),       # facilitated: outer face
        Param("K_in", 1.0, 0.01, 20.0),        # facilitated: inner face
        Param("Km", 1.0, 0.01, 20.0),          # active transport
        # V_cell / V_medium: cells are a small fraction of the culture
        Param("volRatio", 0.01, 0.0001, 1.0),
    )

    options = (Option(TRANSPORT, "transport",
                      [SIMPLE, FACILITATED, ACTIVE], 0),)

    def _mode(self, options):
        return (options or {}).get(self.TRANSPORT, self.SIMPLE)

    def _ab(self, species_label, incoming):
        """(A, B) = (source, destination). targets() and compile() must agree."""
        return (incoming or {}).get(self.inputs[0].name), species_label

    def _k_names(self):
        """(K of the source side, K of the destination side). K_out/K_in
        belong to the membrane faces, not to the block direction."""
        return ("K_out", "K_in") if self.into else ("K_in", "K_out")

    def _unneeded(self, options, connected):
        mode = self._mode(options)
        if mode == self.SIMPLE:
            return {"Vmax", "K_out", "K_in", "Km"}
        if mode == self.FACILITATED:
            return {"k", "Km"}
        return {"k", "K_out", "K_in"}          # Active transport

    def targets(self, node):
        a, b = self._ab(node.get("species_label"), node.get("incoming"))
        if not a or not b:
            return []                          # no flux without both sides
        return [(a, "src"), (b, "dst")]

    def compile(self, ctx):
        m = ctx.model
        a, b = self._ab(ctx.species, ctx.incoming)
        if not a or not b:
            return
        k_a, k_b = self._k_names()
        mode = self._mode(ctx.options)

        # ----- v = flux from A to B -----
        if mode == self.SIMPLE:
            # v = k (A - B)
            m.step_list.append(Op_get(model=m, name=ctx.label("k")))
            m.step_list.append(Op_get(model=m, name=a))
            m.step_list.append(Op_get(model=m, name=b))
            m.step_list.append(Op_sign(model=m))
            m.step_list.append(Op_sum(model=m))
            m.step_list.append(Op_prod(model=m))

        elif mode == self.FACILITATED:
            # v = Vmax (A/K_A - B/K_B) / (1 + A/K_A + B/K_B)
            # numerator
            m.step_list.append(Op_get(model=m, name=a))
            m.step_list.append(Op_get(model=m, name=ctx.label(k_a)))
            m.step_list.append(Op_div(model=m))
            m.step_list.append(Op_get(model=m, name=b))
            m.step_list.append(Op_get(model=m, name=ctx.label(k_b)))
            m.step_list.append(Op_div(model=m))
            m.step_list.append(Op_sign(model=m))
            m.step_list.append(Op_sum(model=m))
            m.step_list.append(Op_get(model=m, name=ctx.label("Vmax")))
            m.step_list.append(Op_prod(model=m))

            # denominator (a sum: no sign change here)
            m.step_list.append(Op_get(model=m, name=a))
            m.step_list.append(Op_get(model=m, name=ctx.label(k_a)))
            m.step_list.append(Op_div(model=m))
            m.step_list.append(Op_get(model=m, name=b))
            m.step_list.append(Op_get(model=m, name=ctx.label(k_b)))
            m.step_list.append(Op_div(model=m))
            m.step_list.append(Op_sum(model=m))
            m.step_list.append(Op_const(model=m, value=1.0))
            m.step_list.append(Op_sum(model=m))

            m.step_list.append(Op_div(model=m))

        else:
            # v = Vmax A / (Km + A). A pump only sees its source side, so it
            # can accumulate against the gradient.
            m.step_list.append(Op_get(model=m, name=ctx.label("Vmax")))
            m.step_list.append(Op_get(model=m, name=a))
            m.step_list.append(Op_prod(model=m))
            m.step_list.append(Op_get(model=m, name=ctx.label("Km")))
            m.step_list.append(Op_get(model=m, name=a))
            m.step_list.append(Op_sum(model=m))
            m.step_list.append(Op_div(model=m))

        # The extracellular side carries volRatio
        if ctx.role == ("src" if self.into else "dst"):
            m.step_list.append(Op_get(model=m, name=ctx.label("volRatio")))
            m.step_list.append(Op_prod(model=m))
        # The source loses, the destination gains
        if ctx.role == "src":
            m.step_list.append(Op_sign(model=m))

class CellEntrySpec(MembraneSpec):
    key = "cell_entry"
    label = "Cell entry"
    hint = ("**Cell entry**: moves a species from the medium into the cell.\n"
            "- **Simple diffusion**: `v = k · (S_out - S_in)`; stops when "
            "both sides are equal.\n"
            "- **Facilitated diffusion**: a carrier; saturates but is still "
            "passive.\n"
            "- **Active transport**: a pump, "
            "`v = Vmax · S_out / (Km + S_out)`; can accumulate inside.\n\n"
            "`volRatio` = V_cell / V_medium scales the change in the medium.")
    inputs = (Pin("external", "extra"),)
    outputs = (Pin("internal", "function"), Pin("deg", "degrad"))
    species_field = "internal"
    compartment = "internal"
    arrow = ["external", None]
    into = True

class ExportSpec(MembraneSpec):
    key = "export"
    label = "Export"
    hint = ("**Export**: moves a species out of the cell. Same three modes as "
            "**Cell entry**.\n\n"
            "Only *active transport* really exports: the passive modes follow "
            "the gradient, so do not wire Export and Cell entry on the same "
            "pair of species (the flux would count twice).")
    inputs = (Pin("internal", "species"),)
    outputs = (Pin("external", "extra"), Pin("deg", "degrad"))
    params = MembraneSpec.params + (Param("D", 0.2, 0.0, 2.0),)
    species_field = "external"
    compartment = "external"
    arrow = ["internal", None]
    into = False

class ProbeSpec(BlockSpec):
    key = "probe"
    label = "Link probe"
    hint = ("**Link probe**: read-only. Put it in the middle of a link to plot "
            "the term flowing through it.\n\n"
            "It also lets a block feed itself (self-repression or "
            "self-activation), since a block cannot be linked to itself "
            "directly.")
    inputs = (Pin("in", "pass"),)
    outputs = (Pin("out", "pass"),)
    is_probe = True

class CustomSpec(BlockSpec):
    """Placeholder: no compile() yet, so the base class raises
    NotImplementedError and the results screen reports it."""
    key = "custom"
    label = "Custom term"
    hint = ("**Custom term** *(coming soon)*: a free expression for anything "
            "the catalog does not cover.\n\n"
            "> It cannot be simulated yet.")
    inputs = (Pin("in", "species"),)
    outputs = (Pin("out", "function"), Pin("deg", "degrad"))
    species_field = "produces"
    is_custom = True
    compartment = "internal"

# ======================================================================
# A BLOCK PLACED ON THE BOARD
# ======================================================================
class Block:
    """State of one node of the editor: what does NOT belong to the type."""

    def __init__(self, spec, index, node_tag):
        self.spec = spec
        self.index = index
        self.node_tag = node_tag

        # The title can be renamed without touching the type
        self.label = spec.label
        self.name = f"S{index}" if spec.species_field else None

        self.params = {p.name: p.default for p in spec.params}
        self.options = {o.key: o.choices[o.default] for o in spec.options}

        self.collapsed = False
        # Node attribute showing each parameter (to hide the unneeded ones)
        self.param_attrs = {}
        # Items hidden when collapsed (the icon and the pins never are)
        self.body = []
        self.pin_texts = []

    @property
    def key(self):
        return self.spec.key

    def param_range(self, pname):
        return self.spec.param_range(pname)

    def needed_params(self, connected):
        return self.spec.needed_params(self.options, connected)


# ======================================================================
# CATALOG
# ======================================================================
BLOCK_CATALOG = [
    ProductionSpec(),
    DegradationSpec(),
    BindingSpec(),
    ExtracellularSpec(),
    CellEntrySpec(),
    ExportSpec(),
    CatalysisSpec(),
    ProbeSpec(),
    CustomSpec(),
]

BLOCKS = {spec.key: spec for spec in BLOCK_CATALOG}
