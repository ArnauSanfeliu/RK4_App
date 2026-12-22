"""SBML export and import (SBML Level 3 Version 2, core).

Export
------
The SBML model is generated from the COMPILED circuit, i.e. from the very
operator list the simulator integrates (cModel.step_list), so both always
agree:

  - every state variable -> a species with a rateRule (d/dt = expression)
  - every parameter      -> a constant parameter
  - a rapid equilibrium  -> assignment rules (closed form when n1 = n2 = 1,
                            or a homodimer), otherwise an algebraic rule
  - time-dependent supplies use the SBML `time` symbol (piecewise, sin, exp)

Concentrations are used directly; the compartments `cell` and `medium` have
size 1 and the volume ratio appears explicitly in the equations (volRatio),
exactly as in the simulator.

The full circuit (blocks, links, layout) also travels inside the model
<annotation>, so a file exported here imports back as the same board.

Import
------
  - An SBML file exported by this program carries the circuit in its
    <annotation>: it comes back as the same board. Parameter values and
    initial concentrations edited in another tool (COPASI, Tellurium...)
    ARE read back from the SBML body.
  - Any other SBML file (e.g. exported by COPASI) is rebuilt with blocks:
    the rate rules and reactions are expanded into terms and every term is
    matched to a block of the catalogue (Production with Hill terms,
    Degradation, kinetic Complex formation, Catalysis, Cell entry / Export,
    Extracellular supplies). Whatever cannot be represented (events,
    algebraic rules, units, terms with no block...) is left out and listed
    in graph["import_warnings"], shown in the diagnostics panel.
"""

import copy
import json
import math
import random
import re
import xml.etree.ElementTree as ET

from cBareBones import (Op_bind_eq, Op_const, Op_div, Op_exp, Op_get,
                        Op_pow, Op_prod, Op_probe, Op_set, Op_set_der,
                        Op_sign, Op_sin, Op_step, Op_subs, Op_sum)
from cBlocks import BLOCKS
from cBlocks import BindingSpec as BindingNames
from cBlocks import ExtracellularSpec as ExtracellularNames
from cBlocks import MembraneSpec as MembraneSpecNames
from cCompiler import compile_graph, normalize_graph
from cModel import Model

SBML_NS = "http://www.sbml.org/sbml/level3/version2/core"
MATH_NS = "http://www.w3.org/1998/Math/MathML"
XHTML_NS = "http://www.w3.org/1999/xhtml"
RK4_NS = "https://2026.igem.wiki/upf-barcelona/rk4-solver"
TIME_URL = "http://www.sbml.org/sbml/symbols/time"

ET.register_namespace("", SBML_NS)
ET.register_namespace("rk4", RK4_NS)
ET.register_namespace("xhtml", XHTML_NS)
ET.register_namespace("math", MATH_NS)


# ======================================================================
# EXPRESSIONS
# ======================================================================
# Small expression trees, built from the operator stack:
#   ("cn", value) ("ci", name) ("time",) ("pi",)
#   (op, a, b) with op in plus/minus/times/divide/power/geq/lt/and
#   ("neg", a) ("exp", a) ("sin", a) ("sqrt", a)
#   ("piecewise", value, condition, otherwise)

def _bin(op, a, b):
    return (op, a, b)


def compile_model(graph):
    """Compile the graph exactly like the Engine does. Returns the Model."""
    model = Model()
    compile_graph(graph, model,
                  combine=lambda m: m.step_list.append(Op_sum(model=m)),
                  finish=lambda m, sp: m.step_list.append(Op_set_der(model=m, name=sp)))
    model.solve_dS()                 # initial values of the algebraic variables
    return model


def model_equations(model):
    """Translate the operator list into expressions.

    Returns (rate_rules {state variable: expression}, [Op_bind_eq]).
    """
    stack, aux, rates, equilibria = [], {}, {}, []
    for op in model.step_list:
        if isinstance(op, Op_get):
            if op.name == "t":
                stack.append(("time",))
            elif op.name in aux:
                stack.append(aux[op.name])
            else:
                stack.append(("ci", op.name))
        elif isinstance(op, Op_const):
            stack.append(("cn", float(op.value)))
        elif isinstance(op, (Op_sum, Op_subs, Op_prod, Op_div, Op_pow)):
            b, a = stack.pop(), stack.pop()
            name = {Op_sum: "plus", Op_subs: "minus", Op_prod: "times",
                    Op_div: "divide", Op_pow: "power"}[type(op)]
            stack.append(_bin(name, a, b))
        elif isinstance(op, Op_sign):
            stack.append(("neg", stack.pop()))
        elif isinstance(op, Op_exp):
            stack.append(("exp", stack.pop()))
        elif isinstance(op, Op_step):
            # 1 while t_on <= t < t_off, else 0
            cond = _bin("and", _bin("geq", ("time",), ("ci", op.t_on)),
                        _bin("lt", ("time",), ("ci", op.t_off)))
            stack.append(("piecewise", ("cn", 1.0), cond, ("cn", 0.0)))
        elif isinstance(op, Op_sin):
            # (1 + sin(2 pi t / T)) / sin_range
            arg = _bin("divide", _bin("times", _bin("times", ("cn", 2.0), ("pi",)),
                                      ("time",)), ("ci", op.T_period))
            stack.append(_bin("divide", _bin("plus", ("cn", 1.0), ("sin", arg)),
                              ("ci", op.sin_range)))
        elif isinstance(op, Op_set):
            aux[op.name] = stack.pop()
        elif isinstance(op, Op_set_der):
            rates[op.name] = stack.pop()
        elif isinstance(op, Op_bind_eq):
            equilibria.append(op)
        elif isinstance(op, Op_probe):
            pass                       # probes do not change the model
        else:
            raise ValueError(f"SBML export: unsupported operation {op!r}.")
    return rates, equilibria


def evaluate(expr, values, t=0.0):
    """Numerical value of an expression (used by the tests)."""
    kind = expr[0]
    if kind == "cn":
        return expr[1]
    if kind == "ci":
        return values[expr[1]]
    if kind == "time":
        return t
    if kind == "pi":
        return math.pi
    if kind == "neg":
        return -evaluate(expr[1], values, t)
    if kind in ("exp", "sin", "sqrt"):
        return getattr(math, kind)(evaluate(expr[1], values, t))
    if kind == "piecewise":
        return (evaluate(expr[1], values, t) if evaluate(expr[2], values, t)
                else evaluate(expr[3], values, t))
    a, b = evaluate(expr[1], values, t), evaluate(expr[2], values, t)
    return {"plus": lambda: a + b, "minus": lambda: a - b,
            "times": lambda: a * b, "divide": lambda: a / b,
            "power": lambda: a ** b, "geq": lambda: a >= b,
            "lt": lambda: a < b, "and": lambda: bool(a and b)}[kind]()


def to_infix(expr):
    """Readable formula (for the model notes)."""
    kind = expr[0]
    if kind == "cn":
        return f"{expr[1]:g}"
    if kind == "ci":
        return expr[1]
    if kind == "time":
        return "t"
    if kind == "pi":
        return "pi"
    if kind == "neg":
        return f"-({to_infix(expr[1])})"
    if kind in ("exp", "sin", "sqrt"):
        return f"{kind}({to_infix(expr[1])})"
    if kind == "piecewise":
        return (f"({to_infix(expr[1])} if {to_infix(expr[2])} "
                f"else {to_infix(expr[3])})")
    sym = {"plus": "+", "minus": "-", "times": "*", "divide": "/",
           "power": "^", "geq": ">=", "lt": "<", "and": "and"}[kind]
    return f"({to_infix(expr[1])} {sym} {to_infix(expr[2])})"


def _equilibrium_rules(op, n_values):
    """Rules for one rapid equilibrium.

    Returns ([(variable, expression)] assignment rules, [expression]
    algebraic rules (expression = 0)).
    """
    a, at, b, bt, c = op.a, ("ci", op.a_tot), op.b, None, op.c
    kd = ("ci", op.kd)
    n1 = n_values.get(op.n1, 1.0)
    assign, algebraic = [], []
    if b is None:
        if n1 == 1:
            # C = A_T / (1 + KD)
            assign.append((c, _bin("divide", at, _bin("plus", ("cn", 1.0), kd))))
            assign.append((a, _bin("minus", at, ("ci", c))))
        elif n1 == 2:
            # A = 2 A_T / (1 + sqrt(1 + 8 A_T / KD)),  C = A^2 / KD
            root = ("sqrt", _bin("plus", ("cn", 1.0),
                                 _bin("divide", _bin("times", ("cn", 8.0), at), kd)))
            assign.append((a, _bin("divide", _bin("times", ("cn", 2.0), at),
                                   _bin("plus", ("cn", 1.0), root))))
            assign.append((c, _bin("divide", _bin("power", ("ci", a), ("cn", 2.0)), kd)))
        else:
            # KD C - (A_T - n1 C)^n1 = 0
            assign.append((a, _bin("minus", at, _bin("times", ("ci", op.n1), ("ci", c)))))
            algebraic.append(_bin("minus", _bin("times", kd, ("ci", c)),
                                  _bin("power", ("ci", a), ("ci", op.n1))))
        return assign, algebraic

    bt = ("ci", op.b_tot)
    n2 = n_values.get(op.n2, 1.0)
    if n1 == 1 and n2 == 1:
        # C = (S - sqrt(S^2 - 4 A_T B_T)) / 2,  S = A_T + B_T + KD
        s = _bin("plus", _bin("plus", at, bt), kd)
        disc = _bin("minus", _bin("power", s, ("cn", 2.0)),
                    _bin("times", _bin("times", ("cn", 4.0), at), bt))
        assign.append((c, _bin("divide", _bin("minus", s, ("sqrt", disc)), ("cn", 2.0))))
        assign.append((a, _bin("minus", at, ("ci", c))))
        assign.append((b, _bin("minus", bt, ("ci", c))))
    else:
        # KD C - A^n1 B^n2 = 0, with A = A_T - n1 C and B = B_T - n2 C
        assign.append((a, _bin("minus", at, _bin("times", ("ci", op.n1), ("ci", c)))))
        assign.append((b, _bin("minus", bt, _bin("times", ("ci", op.n2), ("ci", c)))))
        algebraic.append(_bin("minus", _bin("times", kd, ("ci", c)),
                              _bin("times", _bin("power", ("ci", a), ("ci", op.n1)),
                                   _bin("power", ("ci", b), ("ci", op.n2)))))
    return assign, algebraic


# ======================================================================
# WRITING
# ======================================================================
def _sid(name, taken):
    """A valid, unique SBML id for `name`."""
    sid = re.sub(r"[^A-Za-z0-9_]", "_", name) or "x"
    if not re.match(r"[A-Za-z_]", sid):
        sid = "_" + sid
    base, i = sid, 2
    while sid in taken:
        sid, i = f"{base}_{i}", i + 1
    taken.add(sid)
    return sid


def _q(tag, ns=SBML_NS):
    return f"{{{ns}}}{tag}"


def _mathml(expr, ids):
    """Expression -> MathML element."""
    m = lambda tag: ET.Element(_q(tag, MATH_NS))
    kind = expr[0]
    if kind == "cn":
        el = m("cn")
        v = expr[1]
        if float(v).is_integer():
            el.set("type", "integer")
            el.text = str(int(v))
        else:
            el.text = repr(float(v))
        return el
    if kind == "ci":
        el = m("ci")
        el.text = ids[expr[1]]
        return el
    if kind == "time":
        el = m("csymbol")
        el.set("definitionURL", TIME_URL)
        el.text = "t"
        return el
    if kind == "pi":
        return m("pi")
    if kind == "piecewise":
        pw, piece, other = m("piecewise"), m("piece"), m("otherwise")
        piece.append(_mathml(expr[1], ids))
        piece.append(_mathml(expr[2], ids))
        other.append(_mathml(expr[3], ids))
        pw.extend([piece, other])
        return pw
    apply = m("apply")
    op = {"neg": "minus", "sqrt": "root"}.get(kind, kind)
    apply.append(m(op))
    for arg in expr[1:]:
        apply.append(_mathml(arg, ids))
    return apply


def _math(expr, ids):
    root = ET.Element(_q("math", MATH_NS))
    root.append(_mathml(expr, ids))
    return root


def graph_to_sbml(graph):
    """The SBML document (as a string) for a circuit graph."""
    model = compile_model(graph)
    rates, eqs = model_equations(model)
    n_values = {k: p.value for k, p in model.params_dict.items()}

    # Compartment of every species name
    compartments = {}
    for sp in graph.get("species", []):
        if isinstance(sp, dict):
            compartments[sp["name"]] = ("medium" if sp.get("compartment") == "external"
                                        else "cell")
    for op in eqs:                                  # totals live with their species
        compartments[op.a_tot] = compartments.get(op.a, "cell")
        if op.b_tot:
            compartments[op.b_tot] = compartments.get(op.b, "cell")

    taken = set()
    ids = {}
    for name in (list(model.state_var_dict) + list(model.algebraic_dict)
                 + list(model.params_dict)):
        if name not in ids:
            ids[name] = _sid(name, taken)

    title = graph.get("name") or "circuit"
    sbml = ET.Element(_q("sbml"), {"level": "3", "version": "2"})
    mdl = ET.SubElement(sbml, _q("model"), {"id": _sid(title, set()), "name": title})

    # --- notes: what this is, and the equations in plain text ---
    notes = ET.SubElement(mdl, _q("notes"))
    body = ET.SubElement(notes, f"{{{XHTML_NS}}}body")
    lines = [f"Exported by RK4 solver (Vinesys iGEM team) from the circuit '{title}'.",
             "Concentrations; compartments have size 1 and the volume ratio "
             "between cell and medium appears explicitly (volRatio)."]
    lines += [f"d{name}/dt = {to_infix(expr)}" for name, expr in rates.items()]
    for line in lines:
        ET.SubElement(body, f"{{{XHTML_NS}}}p").text = line

    # --- annotation: the circuit itself, for re-import ---
    ann = ET.SubElement(mdl, _q("annotation"))
    circuit = ET.SubElement(ann, _q("circuit", RK4_NS), {"version": "1"})
    circuit.text = json.dumps(graph, ensure_ascii=False)

    comps = ET.SubElement(mdl, _q("listOfCompartments"))
    for cid in ("cell", "medium"):
        ET.SubElement(comps, _q("compartment"), {
            "id": cid, "spatialDimensions": "3", "size": "1", "constant": "true"})

    # --- species: state variables (integrated) and algebraic ones ---
    species = ET.SubElement(mdl, _q("listOfSpecies"))
    for name, var in list(model.state_var_dict.items()) + list(model.algebraic_dict.items()):
        ET.SubElement(species, _q("species"), {
            "id": ids[name], "name": name,
            "compartment": compartments.get(name, "cell"),
            "initialConcentration": repr(float(var.value)),
            "hasOnlySubstanceUnits": "false", "boundaryCondition": "false",
            "constant": "false"})

    params = ET.SubElement(mdl, _q("listOfParameters"))
    for name, par in model.params_dict.items():
        ET.SubElement(params, _q("parameter"), {
            "id": ids[name], "name": name, "value": repr(float(par.value)),
            "constant": "true"})

    rules = ET.SubElement(mdl, _q("listOfRules"))
    for op in eqs:
        assign, algebraic = _equilibrium_rules(op, n_values)
        for var, expr in assign:
            rule = ET.SubElement(rules, _q("assignmentRule"), {"variable": ids[var]})
            rule.append(_math(expr, ids))
        for expr in algebraic:
            rule = ET.SubElement(rules, _q("algebraicRule"))
            rule.append(_math(expr, ids))
    for name, expr in rates.items():
        rule = ET.SubElement(rules, _q("rateRule"), {"variable": ids[name]})
        rule.append(_math(expr, ids))
    if not len(rules):
        mdl.remove(rules)

    ET.indent(sbml, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(sbml, encoding="unicode")


def write_sbml(graph, path):
    """Write the circuit as SBML. Raises ValueError if it cannot compile."""
    try:
        text = graph_to_sbml(graph)
    except NotImplementedError as exc:
        raise ValueError(str(exc))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path



# ======================================================================
# READING
# ======================================================================
def read_sbml(path):
    """Read an SBML file into a circuit.

      - Exported by this program: the circuit travels in the annotation and
        comes back exactly (parameter values and initial concentrations
        edited in another tool are read from the SBML body).
      - Any other SBML (COPASI, Tellurium...): the equations are rebuilt
        with blocks (see _SBMLImporter). Whatever the blocks cannot
        represent is left out and listed in graph["import_warnings"], which
        the editor shows in the diagnostics panel.
    """
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"{path}: not a valid XML file ({exc}).")
    if not root.tag.endswith("sbml"):
        raise ValueError(f"{path}: not an SBML file.")

    node = root.find(f".//{{{RK4_NS}}}circuit")
    if node is not None and (node.text or "").strip():
        try:
            graph = json.loads(node.text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: the circuit annotation is damaged ({exc}).")
        graph = normalize_graph(graph, path)
        _apply_sbml_values(root, graph)
        return graph

    graph = _SBMLImporter(root, path).run()
    return normalize_graph(graph, path)


def _apply_sbml_values(root, graph):
    """Copy parameter values and initial concentrations from the SBML body
    (they may have been edited in another tool). Matched by `name`."""
    ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
    values = {}
    for par in root.iter(f"{ns}parameter"):
        try:
            values[par.get("name") or par.get("id")] = float(par.get("value"))
        except (TypeError, ValueError):
            pass
    for nd in graph.get("nodes", []):
        labels = nd.get("param_labels") or {}
        for raw, meta in (nd.get("params") or {}).items():
            label = labels.get(raw, meta.get("label"))
            if label in values:
                meta["value"] = values[label]
                meta["max"] = max(float(meta.get("max", values[label])), values[label])
                nd.setdefault("param_values", {})[label] = values[label]

    # Initial concentrations of the integrated species. In a rapid
    # equilibrium the integrated one is the total ("A_tot"), and the
    # circuit stores it under the species name ("A").
    names = set(graph.get("species_names") or [])
    initials = graph.setdefault("initials", {})
    sbml_species = {}
    for sp in root.iter(f"{ns}species"):
        try:
            sbml_species[sp.get("name") or sp.get("id")] = float(sp.get("initialConcentration"))
        except (TypeError, ValueError):
            pass
    for name, value in sbml_species.items():
        if name.endswith("_tot") and name[:-4] in names:
            initials[name[:-4]] = value
        elif name in names and f"{name}_tot" not in sbml_species:
            initials[name] = value


# ======================================================================
# READING ANY OTHER SBML (COPASI, Tellurium...)
# ======================================================================
# How it works
#   1. Read the SBML: function definitions, compartments, parameters,
#      species, rules, initial assignments and reactions.
#   2. Build d[X]/dt for every integrated species: its rateRule, or the sum
#      of stoichiometry * rate / volume of the reactions it takes part in.
#      Function definitions, local parameters and assignment rules are
#      substituted; fixed species and compartments are constants.
#   3. Expand every d[X]/dt into a sum of TERMS (products of numbers,
#      parameters, species powers and denominators).
#   4. Recognise the terms of every block of the catalogue: Production
#      (constant or Hill), Degradation, Complex formation (kinetic),
#      Catalysis, Cell entry / Export and the Extracellular supplies.
#      Terms shared by two species (what one loses, the other gains) are
#      matched as one block.
#   5. Build the circuit (nodes, links, layout) and check numerically that
#      the compiled circuit gives the same derivatives as the SBML.
# Every term or element that cannot be represented is left out with a
# warning. Notes, annotations and other metadata are ignored silently.

_EXTERNAL_HINT = re.compile(
    r"medium|media|extern|extracell|outside|environment|culture|bulk|"
    r"supernatant|^out", re.IGNORECASE)

# Mirrors BlackboardTab.PARAM_PIN, so the labels look like the board's (the
# board recomputes them anyway when it loads the circuit).
_PARAM_PIN = {
    ("production", "K_rep"): "repression",
    ("production", "n_rep"): "repression",
    ("production", "K_act"): "activation",
    ("production", "n_act"): "activation",
    ("binding", "n1"): "species 1",
    ("binding", "n2"): "species 2",
    ("catalysis", "kcat"): "enzyme",
    ("catalysis", "Km"): "substrate",
    ("cell_entry", "Vmax"): "external",
    ("cell_entry", "Km"): "external",
    ("export", "Vmax"): "internal",
    ("export", "Km"): "internal",
}

# Output pin that carries the declared species of each block
_MAIN_OUT = {"production": "function", "binding": "complex",
             "catalysis": "product", "extracellular": "species",
             "cell_entry": "internal", "export": "external", "probe": "out"}

# Which block declares a species when several do (most natural first)
_DECLARER_ORDER = ("production", "extracellular", "binding", "catalysis",
                   "cell_entry", "export")

_AVOGADRO = 6.02214179e23
_TOL = 1e-9


class _Unsupported(Exception):
    """A piece of SBML that cannot be turned into blocks (says what)."""


def _close(a, b, tol=_TOL):
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _num(v):
    return f"{v:.6g}"


# ----------------------------------------------------------------------
# MathML -> expression
# ----------------------------------------------------------------------
# Raw expressions (as read):
#   ("num", v) ("sym", id) ("time",) ("call", function id, args)
#   ("op", name, args) ("pw", ((value, condition), ...), otherwise)
# Resolved expressions (symbols substituted): "sym" and "call" become
#   ("x", species name)   an integrated species
#   ("p", key)            a constant (parameter, compartment, fixed species)

_UNARY = {
    "exp": math.exp, "ln": math.log, "abs": abs, "floor": math.floor,
    "ceiling": math.ceil, "factorial": lambda x: math.gamma(x + 1),
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "sec": lambda x: 1 / math.cos(x), "csc": lambda x: 1 / math.sin(x),
    "cot": lambda x: 1 / math.tan(x), "sinh": math.sinh, "cosh": math.cosh,
    "tanh": math.tanh, "arcsin": math.asin, "arccos": math.acos,
    "arctan": math.atan, "not": lambda x: float(not x),
}
_NARY = {"plus", "minus", "times", "divide", "power", "log", "eq", "neq",
         "gt", "lt", "geq", "leq", "and", "or", "xor", "max", "min", "rem",
         "quotient", "implies"}


def _tag(el):
    return el.tag.rsplit("}", 1)[-1]


def _children(el):
    return [c for c in el if _tag(c) not in ("annotation", "annotation-xml")]


def _cn_value(el):
    kind = el.get("type", "real")
    first = (el.text or "").strip()
    sep = el.find(f"{{{MATH_NS}}}sep")
    second = (sep.tail or "").strip() if sep is not None else None
    try:
        if kind == "e-notation":
            return float(first) * 10.0 ** float(second)
        if kind == "rational":
            return float(first) / float(second)
        return float(first)
    except (TypeError, ValueError, ZeroDivisionError):
        raise _Unsupported(f"the number '{first}'")


def _read_mathml(el):
    """MathML element -> raw expression."""
    tag = _tag(el)
    if tag == "math" or tag == "semantics":
        kids = _children(el)
        if not kids:
            raise _Unsupported("an empty <math>")
        return _read_mathml(kids[0])
    if tag == "cn":
        return ("num", _cn_value(el))
    if tag == "ci":
        return ("sym", (el.text or "").strip())
    if tag == "csymbol":
        url = el.get("definitionURL", "")
        if url.endswith("/time"):
            return ("time",)
        if url.endswith("/avogadro"):
            return ("num", _AVOGADRO)
        raise _Unsupported(f"the SBML symbol '{url.rsplit('/', 1)[-1]}'")
    consts = {"true": 1.0, "false": 0.0, "pi": math.pi,
              "exponentiale": math.e, "infinity": math.inf,
              "notanumber": math.nan}
    if tag in consts:
        return ("num", consts[tag])
    if tag == "piecewise":
        pieces, other = [], ("num", math.nan)
        for kid in _children(el):
            parts = _children(kid)
            if _tag(kid) == "piece" and len(parts) == 2:
                pieces.append((_read_mathml(parts[0]), _read_mathml(parts[1])))
            elif _tag(kid) == "otherwise" and parts:
                other = _read_mathml(parts[0])
        return ("pw", tuple(pieces), other)
    if tag == "apply":
        kids = _children(el)
        if not kids:
            raise _Unsupported("an empty <apply>")
        head, rest = kids[0], kids[1:]
        quals = {_tag(k): k for k in rest if _tag(k) in ("degree", "logbase", "bvar")}
        args = tuple(_read_mathml(k) for k in rest
                     if _tag(k) not in ("degree", "logbase", "bvar"))
        htag = _tag(head)
        if htag == "ci":
            return ("call", (head.text or "").strip(), args)
        if htag == "csymbol":
            url = head.get("definitionURL", "")
            raise _Unsupported(f"the SBML function '{url.rsplit('/', 1)[-1]}'")
        if htag == "root":
            deg = (_read_mathml(_children(quals["degree"])[0]) if "degree" in quals
                   else ("num", 2.0))
            return ("op", "power", (args[0], ("op", "divide", (("num", 1.0), deg))))
        if htag == "log":
            base = (_read_mathml(_children(quals["logbase"])[0]) if "logbase" in quals
                    else ("num", 10.0))
            return ("op", "log", (base, args[0]))
        if htag in _UNARY or htag in _NARY:
            return ("op", htag, args)
        raise _Unsupported(f"the MathML operator '{htag}'")
    raise _Unsupported(f"the MathML element '{tag}'")


def _apply_op(name, v):
    if name == "plus":
        return sum(v)
    if name == "minus":
        return -v[0] if len(v) == 1 else v[0] - v[1]
    if name == "times":
        return math.prod(v)
    if name == "divide":
        return v[0] / v[1]
    if name == "power":
        r = v[0] ** v[1]
        return math.nan if isinstance(r, complex) else r
    if name == "log":
        return math.log(v[1], v[0])
    if name in _UNARY:
        return float(_UNARY[name](v[0]))
    if name in ("eq", "neq", "gt", "lt", "geq", "leq"):
        op = {"eq": lambda a, b: a == b, "neq": lambda a, b: a != b,
              "gt": lambda a, b: a > b, "lt": lambda a, b: a < b,
              "geq": lambda a, b: a >= b, "leq": lambda a, b: a <= b}[name]
        return float(all(op(a, b) for a, b in zip(v, v[1:])))
    if name == "and":
        return float(all(v))
    if name == "or":
        return float(any(v))
    if name == "xor":
        return float(sum(bool(x) for x in v) % 2 == 1)
    if name == "implies":
        return float((not v[0]) or v[1])
    if name == "max":
        return max(v)
    if name == "min":
        return min(v)
    if name == "rem":
        return math.fmod(v[0], v[1])
    if name == "quotient":
        return float(math.trunc(v[0] / v[1]))
    raise _Unsupported(f"the operator '{name}'")


def _ev(e, env, t):
    """Value of a resolved expression. env: {("x", name) | ("p", key): value}."""
    kind = e[0]
    if kind == "num":
        return e[1]
    if kind == "time":
        return t
    if kind in ("x", "p"):
        return env[e]
    if kind == "pw":
        for value, cond in e[1]:
            if _ev(cond, env, t):
                return _ev(value, env, t)
        return _ev(e[2], env, t)
    if kind == "op":
        try:
            return _apply_op(e[1], [_ev(a, env, t) for a in e[2]])
        except (ZeroDivisionError, OverflowError, ValueError):
            return math.nan
    raise _Unsupported(f"'{kind}'")


def _has_var(e):
    """True if the expression depends on a species or on time."""
    kind = e[0]
    if kind in ("x", "time"):
        return True
    if kind == "op":
        return any(_has_var(a) for a in e[2])
    if kind == "pw":
        return (any(_has_var(v) or _has_var(c) for v, c in e[1])
                or _has_var(e[2]))
    return False


# ----------------------------------------------------------------------
# THE IMPORTER
# ----------------------------------------------------------------------
class _SBMLImporter:
    """Turns a general SBML model into a circuit graph (see the comment
    above). One instance per file."""

    def __init__(self, root, path):
        self.path = path
        self.ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
        self.model = root.find(self.ns + "model")
        if self.model is None:
            raise ValueError(f"{path}: the SBML file has no <model>.")
        self.warnings = []

        self.fdefs = {}          # function id -> (bvars, body)
        self.comps = {}          # compartment id -> {"size", "name"}
        self.consts = {}         # ("p", key) -> value
        self.const_names = {}    # ("p", key) -> name shown in messages
        self.const_of = {}       # SBML id -> ("p", key)
        self.species = {}        # species id -> {...}
        self.sp_name = {}        # species id -> board name
        self.assign = {}         # id -> raw expression (assignment rules)
        self.rate_rules = {}     # id -> raw expression
        self.init_assign = {}    # id -> raw expression
        self.reactions = []
        self.order = []          # board names of the integrated species
        self.kind = {}           # board name -> "internal" | "external"

        # Term algebra
        self.sums = {}           # sum atom -> its normalized terms
        self.pool = {}           # species -> [[term, used]]
        self.raw_derivs = {}     # species -> [resolved expressions]
        self.blocks = []         # recognised blocks (descriptions)

    # --- helpers ---------------------------------------------------------
    def warn(self, msg):
        if msg not in self.warnings:
            self.warnings.append(msg)

    def q(self, tag):
        return self.ns + tag

    def items(self, list_tag, item_tag, parent=None):
        lst = (parent if parent is not None else self.model).find(self.q(list_tag))
        return [] if lst is None else lst.findall(self.q(item_tag))

    def math_of(self, el):
        m = el.find(f"{{{MATH_NS}}}math")
        if m is None:
            raise _Unsupported("a missing <math>")
        return _read_mathml(m)

    @staticmethod
    def fnum(el, attr, default=None):
        try:
            return float(el.get(attr))
        except (TypeError, ValueError):
            return default

    # --- 1. reading ------------------------------------------------------
    def run(self):
        self._warn_unsupported_elements()
        self._read_functions()
        self._read_compartments()
        self._read_parameters()
        self._read_species()
        self._read_rules()
        self._read_reactions()
        self._classify_species()
        self._initial_values()
        self._derivatives()
        self._recognise()
        graph = self._build_graph()
        self._verify(graph)
        graph["import_warnings"] = list(self.warnings)
        return graph

    def _warn_unsupported_elements(self):
        m = self.model
        n = len(self.items("listOfEvents", "event"))
        if n:
            self.warn(f"{n} event{'s' if n > 1 else ''} ignored: the app has "
                      f"no events (use an *Extracellular* supply for inputs "
                      f"that change in time).")
        n = len(self.items("listOfConstraints", "constraint"))
        if n:
            self.warn(f"{n} constraint{'s' if n > 1 else ''} ignored.")
        if self.items("listOfUnitDefinitions", "unitDefinition") or any(
                m.get(a) for a in ("substanceUnits", "timeUnits", "volumeUnits",
                                   "extentUnits")):
            self.warn("Units ignored: the app works with plain numbers. "
                      "Values are read as they are written in the file.")
        if self.items("listOfSpeciesTypes", "speciesType") or \
                self.items("listOfCompartmentTypes", "compartmentType"):
            self.warn("Species and compartment types ignored.")
        if m.get("conversionFactor"):
            self.warn("The model conversion factor is ignored.")

    def _read_functions(self):
        for fd in self.items("listOfFunctionDefinitions", "functionDefinition"):
            fid = fd.get("id")
            try:
                m = fd.find(f"{{{MATH_NS}}}math")
                lam = next((k for k in _children(m) if _tag(k) in ("lambda", "semantics")), None)
                if lam is not None and _tag(lam) == "semantics":
                    lam = _children(lam)[0]
                if lam is None or _tag(lam) != "lambda":
                    raise _Unsupported("no lambda")
                parts = _children(lam)
                bvars = [(_children(b)[0].text or "").strip()
                         for b in parts if _tag(b) == "bvar"]
                body = [b for b in parts if _tag(b) != "bvar"]
                self.fdefs[fid] = (bvars, _read_mathml(body[0]))
            except (_Unsupported, AttributeError, IndexError, TypeError) as exc:
                self.warn(f"Function `{fd.get('name') or fid}` could not be "
                          f"read ({exc}); equations that use it are ignored.")

    def _add_const(self, sid, key, value, name):
        p = ("p", key)
        self.consts[p] = value
        self.const_names[p] = name
        if sid is not None:
            self.const_of[sid] = p
        return p

    def _read_compartments(self):
        for c in self.items("listOfCompartments", "compartment"):
            cid = c.get("id")
            size = self.fnum(c, "size", self.fnum(c, "volume", None))
            if size is None:
                size = 1.0
            self.comps[cid] = {"size": size, "name": c.get("name") or cid}
            self._add_const(cid, f"comp:{cid}", size, c.get("name") or cid)

    def _read_parameters(self):
        for p in self.items("listOfParameters", "parameter"):
            pid = p.get("id")
            value = self.fnum(p, "value", 0.0)
            self._add_const(pid, f"par:{pid}", value, p.get("name") or pid)

    def _read_species(self):
        used = {"t"}
        for s in self.items("listOfSpecies", "species"):
            sid = s.get("id")
            hosu = s.get("hasOnlySubstanceUnits") == "true"
            comp = s.get("compartment")
            vol = self.comps.get(comp, {"size": 1.0})["size"]
            conc = self.fnum(s, "initialConcentration")
            amount = self.fnum(s, "initialAmount")
            if hosu:
                init = amount if amount is not None else (
                    conc * vol if conc is not None else 0.0)
            else:
                init = conc if conc is not None else (
                    amount / vol if amount is not None and vol else 0.0)
            self.species[sid] = {
                "comp": comp, "hosu": hosu,
                "boundary": s.get("boundaryCondition") == "true",
                "constant": s.get("constant") == "true",
                "init": init}
            # Board name: the SBML name if it is a valid identifier
            label = s.get("name") or sid
            name = re.sub(r"[^A-Za-z0-9_]", "_", label) or "S"
            if not re.match(r"[A-Za-z_]", name):
                name = "S_" + name
            if name.startswith("__"):
                name = name.lstrip("_") or "S"
            base, i = name, 2
            while name in used:
                name, i = f"{base}_{i}", i + 1
            used.add(name)
            if name != label:
                self.warn(f"Species `{label}` renamed to `{name}` (names must "
                          f"be simple identifiers and unique).")
            self.sp_name[sid] = name
            if hosu and vol != 1.0:
                self.warn(f"`{name}` is measured as an amount in a compartment "
                          f"of size {_num(vol)}: the app uses it as a "
                          f"concentration.")

    def _read_rules(self):
        for r in self.items("listOfRules", "assignmentRule"):
            try:
                self.assign[r.get("variable")] = self.math_of(r)
            except _Unsupported as exc:
                self.warn(f"Assignment rule of `{r.get('variable')}` ignored "
                          f"(uses {exc}).")
        for r in self.items("listOfRules", "rateRule"):
            try:
                self.rate_rules[r.get("variable")] = self.math_of(r)
            except _Unsupported as exc:
                self.rate_rules[r.get("variable")] = exc
        n = len(self.items("listOfRules", "algebraicRule"))
        if n:
            self.warn(f"{n} algebraic rule{'s' if n > 1 else ''} ignored: the "
                      f"app cannot solve general algebraic equations.")
        for ia in self.items("listOfInitialAssignments", "initialAssignment"):
            try:
                self.init_assign[ia.get("symbol")] = self.math_of(ia)
            except _Unsupported as exc:
                self.warn(f"Initial assignment of `{ia.get('symbol')}` ignored "
                          f"(uses {exc}).")
        # ODEs on things that are not species
        for vid in list(self.rate_rules):
            if vid in self.species:
                continue
            what = "compartment" if vid in self.comps else "global quantity"
            name = self.const_names.get(self.const_of.get(vid), vid)
            self.warn(f"The {what} `{name}` has its own ODE, which the app "
                      f"cannot integrate: it stays constant at its initial "
                      f"value.")
            del self.rate_rules[vid]

    def _read_reactions(self):
        for r in self.items("listOfReactions", "reaction"):
            rid = r.get("id")
            rname = r.get("name") or rid
            if r.get("fast") == "true":
                self.warn(f"Reaction `{rname}` is marked *fast*: simulated as "
                          f"a normal reaction.")
            law = r.find(self.q("kineticLaw"))
            if law is None:
                self.warn(f"Reaction `{rname}` has no rate law: ignored.")
                continue
            local = {}
            for tag_l, tag_i in (("listOfParameters", "parameter"),
                                 ("listOfLocalParameters", "localParameter")):
                for p in self.items(tag_l, tag_i, law):
                    pid = p.get("id")
                    local[pid] = self._add_const(
                        None, f"loc:{rid}:{pid}", self.fnum(p, "value", 0.0),
                        f"{p.get('name') or pid} ({rname})")
            try:
                rate = self.math_of(law)
            except _Unsupported as exc:
                self.warn(f"Reaction `{rname}` ignored: its rate law uses {exc}.")
                continue
            refs = []
            for side, sign in (("listOfReactants", -1.0), ("listOfProducts", 1.0)):
                for ref in self.items(side, "speciesReference", r):
                    st = self.fnum(ref, "stoichiometry", 1.0)
                    if ref.find(self.q("stoichiometryMath")) is not None:
                        self.warn(f"Reaction `{rname}`: variable stoichiometry "
                                  f"is not supported, 1 is used.")
                        st = 1.0
                    refs.append((ref.get("species"), sign * st))
            self.reactions.append({"id": rid, "name": rname, "rate": rate,
                                   "local": local, "refs": refs})

    def _classify_species(self):
        """Integrated species get a board name in self.order; the others
        become constants (fixed) or are substituted (assignment rule)."""
        in_reaction = {sid for r in self.reactions for sid, _ in r["refs"]}
        for sid, sp in self.species.items():
            name = self.sp_name[sid]
            if sid in self.assign:
                self.warn(f"`{name}` is given by an assignment rule: its "
                          f"formula is substituted into the equations and it "
                          f"is not a block.")
                continue
            dynamic = sid in self.rate_rules or (
                sid in in_reaction and not sp["boundary"] and not sp["constant"])
            if dynamic:
                self.order.append(name)
                if sid in self.rate_rules and sid in in_reaction and not sp["boundary"]:
                    self.warn(f"`{name}` has a rate rule and also takes part "
                              f"in reactions: only the rate rule is used.")
            else:
                self._add_const(sid, f"fix:{sid}", sp["init"], name)
                if any(sid in self._symbols(e) for e in self._all_math()):
                    self.warn(f"`{name}` is fixed in the SBML model: it is "
                              f"used as the constant {_num(sp['init'])} and "
                              f"has no block.")

        # Compartments: the app has the cell (internal) and the medium
        # (external)
        used = [c for c in self.comps if any(
            self.species[s]["comp"] == c and self.sp_name[s] in self.order
            for s in self.species)]
        external = set()
        if len(used) > 1:
            external = {c for c in used if _EXTERNAL_HINT.search(self.comps[c]["name"])
                        or _EXTERNAL_HINT.search(c)}
            if not external and len(used) == 2:
                a, b = used
                sa, sb = self.comps[a]["size"], self.comps[b]["size"]
                if sa != sb:
                    external = {a if sa > sb else b}
            if not external:
                self.warn("The model has several compartments and none looks "
                          "like the medium: all species are put inside the "
                          "cell.")
            if len(used) - len(external) > 1:
                self.warn("The app has only two compartments (cell and "
                          "medium): " + ", ".join(
                              f"`{self.comps[c]['name']}`" for c in used
                              if c not in external) + " are all the cell.")
        for sid, sp in self.species.items():
            name = self.sp_name[sid]
            if name in self.order:
                self.kind[name] = "external" if sp["comp"] in external else "internal"

    def _all_math(self):
        yield from self.rate_rules.values()
        yield from self.assign.values()
        for r in self.reactions:
            yield r["rate"]

    def _symbols(self, e, out=None):
        out = set() if out is None else out
        if isinstance(e, Exception):
            return out
        kind = e[0]
        if kind == "sym":
            out.add(e[1])
        elif kind == "call":
            for a in e[2]:
                self._symbols(a, out)
            fd = self.fdefs.get(e[1])
            if fd:
                self._symbols(fd[1], out)
        elif kind == "op":
            for a in e[2]:
                self._symbols(a, out)
        elif kind == "pw":
            for v, c in e[1]:
                self._symbols(v, out)
                self._symbols(c, out)
            self._symbols(e[2], out)
        return out

    # --- 2. resolving symbols -------------------------------------------
    def resolve(self, e, local=None, stack=()):
        kind = e[0]
        if kind in ("num", "time"):
            return e
        if kind == "sym":
            sid = e[1]
            if local and sid in local:
                return local[sid]
            if sid in self.assign:
                if sid in stack:
                    raise _Unsupported(f"a circular assignment rule ({sid})")
                return self.resolve(self.assign[sid], None, stack + (sid,))
            if sid in self.species and self.sp_name[sid] in self.order:
                return ("x", self.sp_name[sid])
            if sid in self.const_of:
                return self.const_of[sid]
            raise _Unsupported(f"the unknown symbol '{sid}'")
        if kind == "call":
            fd = self.fdefs.get(e[1])
            if fd is None:
                raise _Unsupported(f"the unknown function '{e[1]}'")
            bvars, body = fd
            if len(bvars) != len(e[2]):
                raise _Unsupported(f"a wrong call to '{e[1]}'")
            args = {b: self.resolve(a, local, stack) for b, a in zip(bvars, e[2])}
            return self.resolve(body, args, stack)
        if kind == "op":
            return ("op", e[1], tuple(self.resolve(a, local, stack) for a in e[2]))
        if kind == "pw":
            return ("pw", tuple((self.resolve(v, local, stack),
                                 self.resolve(c, local, stack)) for v, c in e[1]),
                    self.resolve(e[2], local, stack))
        raise _Unsupported(f"'{kind}'")

    def _initial_values(self):
        """Initial assignments, evaluated at t = 0 (a few passes, so they
        may depend on each other)."""
        if not self.init_assign:
            return
        for _ in range(4):
            env = dict(self.consts)
            for sid, sp in self.species.items():
                if self.sp_name[sid] in self.order:
                    env[("x", self.sp_name[sid])] = sp["init"]
            for sid, expr in self.init_assign.items():
                try:
                    value = _ev(self.resolve(expr), env, 0.0)
                except (_Unsupported, KeyError):
                    continue
                if math.isnan(value):
                    continue
                if sid in self.species:
                    self.species[sid]["init"] = value
                    p = self.const_of.get(sid)
                    if p:
                        self.consts[p] = value
                elif sid in self.const_of:
                    self.consts[self.const_of[sid]] = value

    # --- 3. derivatives as terms -----------------------------------------
    def _derivatives(self):
        raw = {name: [] for name in self.order}
        by_name = {self.sp_name[s]: s for s in self.species}
        for name in self.order:
            sid = by_name[name]
            rule = self.rate_rules.get(sid)
            if isinstance(rule, Exception):
                self.warn(f"The equation of `{name}` uses {rule}: ignored.")
            elif rule is not None:
                try:
                    raw[name].append(self.resolve(rule))
                except _Unsupported as exc:
                    self.warn(f"The equation of `{name}` uses {exc}: ignored.")
        for r in self.reactions:
            try:
                rate = self.resolve(r["rate"], r["local"])
            except _Unsupported as exc:
                self.warn(f"Reaction `{r['name']}` ignored: its rate law "
                          f"uses {exc}.")
                continue
            for sid, st in r["refs"]:
                name = self.sp_name.get(sid)
                sp = self.species.get(sid)
                if name not in raw or sid in self.rate_rules:
                    continue
                if sp["boundary"] or sp["constant"]:
                    continue
                factors = [("num", st), rate]
                if not sp["hosu"]:
                    factors.append(("op", "divide", (("num", 1.0),
                                                     self.const_of[sp["comp"]])))
                raw[name].append(("op", "times", tuple(factors)))

        for name in self.order:
            terms = []
            kept = []
            for e in raw[name]:
                try:
                    terms.extend(self.expand(e))
                    kept.append(e)
                except _Unsupported as exc:
                    self.warn(f"Part of the equation of `{name}` could not be "
                              f"read ({exc}): ignored.")
            self.raw_derivs[name] = kept
            self.pool[name] = [[t, False] for t in self.combine(terms)]

    # Terms: (coef, mono). mono is a sorted tuple of (atom, exponent):
    #   ("x", name)     species         ("p", key)    constant symbol
    #   ("t",)          time            ("s", key)    sum (a denominator)
    #   ("c", expr)     constant expression that is not a product
    #   ("f", name, expr) function of species or time (exp, sin, piecewise...)
    @staticmethod
    def _mono(d):
        return tuple(sorted(((a, e) for a, e in d.items() if abs(e) > 1e-12),
                            key=lambda ae: repr(ae[0])))

    def combine(self, terms):
        acc, scale = {}, {}
        for c, m in terms:
            acc[m] = acc.get(m, 0.0) + c
            scale[m] = max(scale.get(m, 0.0), abs(c))
        return [(c, m) for m, c in acc.items()
                if c != 0 and abs(c) > 1e-12 * scale[m]]

    def mul(self, t1, t2):
        d = dict(t1[1])
        for a, e in t2[1]:
            d[a] = d.get(a, 0.0) + e
        return (t1[0] * t2[0], self._mono(d))

    def mul_sums(self, A, B):
        if len(A) * len(B) > 400:
            raise _Unsupported("an expression too large to expand")
        return self.combine([self.mul(a, b) for a in A for b in B])

    def is_const_atom(self, a):
        k = a[0]
        if k in ("p", "c"):
            return True
        if k == "s":
            return all(self.is_const_term(t) for t in self.sums[a])
        return False

    def is_const_term(self, t):
        return all(self.is_const_atom(a) for a, _ in t[1])

    def const_value(self, e):
        return _ev(e, self.consts, 0.0)

    def expand(self, e):
        """Resolved expression -> list of terms."""
        kind = e[0]
        if kind == "num":
            if math.isnan(e[1]) or math.isinf(e[1]):
                raise _Unsupported(f"the value {e[1]}")
            return [(e[1], ())] if e[1] != 0 else []
        if kind in ("x", "p"):
            return [(1.0, ((e, 1.0),))]
        if kind == "time":
            return [(1.0, ((("t",), 1.0),))]
        if kind == "pw":
            if not _has_var(e):
                return [(1.0, ((("c", e), 1.0),))]
            return [(1.0, ((("f", "piecewise", e), 1.0),))]
        name, args = e[1], e[2]
        if name == "plus":
            return self.combine([t for a in args for t in self.expand(a)])
        if name == "minus":
            if len(args) == 1:
                return [(-c, m) for c, m in self.expand(args[0])]
            return self.combine(self.expand(args[0])
                                + [(-c, m) for c, m in self.expand(args[1])])
        if name == "times":
            out = [(1.0, ())]
            for a in args:
                out = self.mul_sums(out, self.expand(a))
            return out
        if name == "divide":
            return self.mul_sums(self.expand(args[0]),
                                 self.power(self.expand(args[1]), -1.0, e))
        if name == "power":
            if _has_var(args[1]):
                return [(1.0, ((("f", "power", e), 1.0),))]
            n = self.const_value(args[1])
            if math.isnan(n) or math.isinf(n):
                raise _Unsupported("an exponent that is not a number")
            return self.power(self.expand(args[0]), n, e)
        if not _has_var(e):
            v = self.const_value(e)
            if math.isnan(v):
                raise _Unsupported(f"'{name}' of a constant that is not a number")
            return [(1.0, ((("c", e), 1.0),))]
        return [(1.0, ((("f", name, e), 1.0),))]

    def power(self, terms, n, e):
        if n == 0:
            return [(1.0, ())]
        if not terms:
            if n > 0:
                return []
            raise _Unsupported("a division by zero")
        if len(terms) == 1:
            c, m = terms[0]
            if c < 0 and n != int(n):
                return [(1.0, ((("f", "power", e), 1.0),))]
            return [(c ** n, self._mono({a: x * n for a, x in m}))]
        if n == 1:
            return terms
        scale, atom = self.sum_atom(terms)
        return [self.mul(self.power([scale], n, e)[0], (1.0, ((atom, n),)))]

    def sum_atom(self, terms):
        """A sum that cannot be distributed (a denominator) becomes an atom.
        It is normalized (first term = 1) so the same sum written twice is
        the same atom; the scale goes back to the term."""
        def order(t):
            return (not self.is_const_term(t), repr(t[1]))
        first = min(terms, key=order)
        scale = (first[0], tuple((a, x) for a, x in first[1] if self.is_const_atom(a)))
        inv = (1.0 / scale[0], tuple((a, -x) for a, x in scale[1]))
        norm = self.combine([self.mul(t, inv) for t in terms])
        key = tuple(sorted(((float(f"{c:.12g}"), m) for c, m in norm), key=repr))
        atom = ("s", key)
        self.sums[atom] = norm
        return scale, atom

    # --- values and inspection of terms ---------------------------------
    def atom_val(self, a, env, t):
        k = a[0]
        if k in ("p", "x"):
            return env[a]
        if k == "t":
            return t
        if k == "s":
            return sum(self.term_val(u, env, t) for u in self.sums[a])
        return _ev(a[1] if k == "c" else a[2], env, t)

    def term_val(self, term, env, t=0.0):
        v = term[0]
        for a, x in term[1]:
            try:
                v *= self.atom_val(a, env, t) ** x
            except (ZeroDivisionError, OverflowError):
                return math.nan
            if isinstance(v, complex):
                return math.nan
        return v

    def split(self, term):
        """(coef, constant mono, {species: exponent}, {other atom: exponent})"""
        cm, sp, other = [], {}, {}
        for a, x in term[1]:
            if self.is_const_atom(a):
                cm.append((a, x))
            elif a[0] == "x":
                sp[a[1]] = x
            else:
                other[a] = x
        return term[0], tuple(cm), sp, other

    def cval(self, term):
        """Value of the constant part of a term."""
        c, cm, _, _ = self.split(term)
        return self.term_val((c, cm), self.consts)

    def shape(self, term):
        _, _, sp, other = self.split(term)
        return (tuple(sorted(sp.items())), tuple(sorted(other.items(), key=repr)))

    def is_shape(self, term, sp, other=None):
        _, _, s, o = self.split(term)
        return (set(s) == set(sp) and all(_close(s[k], v) for k, v in sp.items())
                and o == (other or {}))

    def ratio(self, t1, t2):
        """(value of t1/t2, constant atoms that differ). Same shape assumed."""
        c1, m1, _, _ = self.split(t1)
        c2, m2, _, _ = self.split(t2)
        d = dict(m1)
        for a, x in m2:
            d[a] = d.get(a, 0.0) - x
        d = {a: x for a, x in d.items() if abs(x) > 1e-12}
        v = self.term_val((c1 / c2, self._mono(d)), self.consts)
        return v, d

    def same(self, t, ref, factor, loose=False):
        """t == factor * ref. `loose` allows ONE extra parameter in the
        ratio (a stoichiometry written as a parameter)."""
        if self.shape(t) != self.shape(ref):
            return False
        v, d = self.ratio(t, ref)
        if len(d) > (1 if loose else 0):
            return False
        return _close(v, factor, 1e-7)

    def take(self, sp, pred):
        for item in self.pool.get(sp, ()):
            if not item[1] and pred(item[0]):
                return item
        return None

    def two_term(self, atom, n_species=1):
        """A denominator a + b R^e (n_species=1) or a + b1 A + b2 B
        (n_species=2). Returns (a, [(species, exponent, b)]) or None."""
        if atom[0] != "s":
            return None
        terms = self.sums[atom]
        if len(terms) != n_species + 1:
            return None
        consts = [t for t in terms if self.is_const_term(t)]
        if len(consts) != 1:
            return None
        rest = []
        for t in terms:
            if t is consts[0]:
                continue
            _, _, sp, other = self.split(t)
            if other or len(sp) != 1:
                return None
            (R, e), = sp.items()
            rest.append((R, e, self.cval(t)))
        if len({r[0] for r in rest}) != len(rest):
            return None
        return self.cval(consts[0]), rest

    # --- 4. recognising the blocks ---------------------------------------
    def add_block(self, key, name=None, target=None, params=None,
                  options=None, incoming=None):
        self.blocks.append({"key": key, "name": name, "target": target,
                            "params": dict(params or {}),
                            "options": dict(options or {}),
                            "incoming": dict(incoming or {})})

    def _recognise(self):
        inside = [s for s in self.order if self.kind[s] == "internal"]
        outside = [s for s in self.order if self.kind[s] == "external"]
        for B in inside:
            for A in outside:
                while (self._transport_simple(A, B) or self._transport_active(A, B)
                       or self._transport_facilitated(A, B)):
                    pass
        for C in inside:
            self._binding(C)
        for P in inside:
            self._catalysis(P)
        for X in self.order:
            self._single(X)
        for X in self.order:
            for term, used in self.pool[X]:
                if not used:
                    self.warn(f"Term `{self.term_text(term)}` of d{X}/dt has "
                              f"no block: ignored.")

    @staticmethod
    def _use(*items):
        for it in items:
            it[1] = True

    def _transport_simple(self, A, B):
        """Cell entry, simple diffusion: B += k(A - B), A -= r k(A - B).
        (Export by simple diffusion gives the same equations.)"""
        for i1 in self.pool[B]:
            t1 = i1[0]
            if i1[1] or not self.is_shape(t1, {A: 1.0}) or t1[0] <= 0:
                continue
            i2 = self.take(B, lambda t: self.is_shape(t, {B: 1.0}) and
                           self.ratio(t, t1)[1] == {} and _close(self.ratio(t, t1)[0], -1, 1e-7))
            if not i2:
                continue
            # A may have other first-order terms (its degradation): try them all
            found = None
            for i3 in self.pool[A]:
                if i3[1] or not self.is_shape(i3[0], {A: 1.0}):
                    continue
                r = -self.ratio(i3[0], t1)[0]
                if not r > 0:
                    continue
                i4 = self.take(A, lambda t: self.is_shape(t, {B: 1.0}) and
                               _close(self.ratio(t, t1)[0], r, 1e-7))
                if i4:
                    found = (i3, i4, r)
                    break
            if not found:
                continue
            i3, i4, r = found
            self._use(i1, i2, i3, i4)
            self.add_block("cell_entry", name=B, incoming={"external": A},
                           options={"transport": MembraneSpecNames.SIMPLE},
                           params={"k": self.cval(t1), "volRatio": r})
            return True
        return False

    def _transport_active(self, A, B):
        """Active transport. Entry: B += Vmax A/(Km+A), A -= r (same).
        Export: B -= Vmax B/(Km+B), A += r (same)."""
        for src, dst, block in ((A, B, "cell_entry"), (B, A, "export")):
            home = B                          # the internal side
            for i1 in self.pool[home]:
                t1 = i1[0]
                _, _, sp, other = self.split(t1)
                if i1[1] or sp != {src: 1.0} or len(other) != 1:
                    continue
                (D, x), = other.items()
                mm = self.two_term(D) if x == -1.0 else None
                if not mm or mm[1][0][0] != src or mm[1][0][1] != 1.0:
                    continue
                if (t1[0] > 0) != (block == "cell_entry"):
                    continue
                other_side = A
                i2 = self.take(other_side, lambda t: self.shape(t) == self.shape(t1)
                               and self.ratio(t, t1)[0] < 0)
                if not i2:
                    continue
                a, ((_, _, b),) = mm
                r = -self.ratio(i2[0], t1)[0]
                if a <= 0 or b == 0:
                    continue
                self._use(i1, i2)
                vmax = abs(self.cval(t1)) / b
                if block == "cell_entry":
                    self.add_block("cell_entry", name=B, incoming={"external": A},
                                   options={"transport": MembraneSpecNames.ACTIVE},
                                   params={"Vmax": vmax, "Km": a / b, "volRatio": r})
                else:
                    self.add_block("export", name=A, incoming={"internal": B},
                                   options={"transport": MembraneSpecNames.ACTIVE},
                                   params={"Vmax": vmax, "Km": a / b, "volRatio": r})
                return True
        return False

    def _transport_facilitated(self, A, B):
        """Cell entry, facilitated: v = Vmax (A/Ko - B/Ki) / (1 + A/Ko + B/Ki),
        B += v, A -= r v. (Facilitated export gives the same equations.)"""
        for i1 in self.pool[B]:
            t1 = i1[0]
            _, _, sp, other = self.split(t1)
            if i1[1] or sp != {A: 1.0} or len(other) != 1 or t1[0] <= 0:
                continue
            (D, x), = other.items()
            fac = self.two_term(D, 2) if x == -1.0 else None
            if not fac or {r[0] for r in fac[1]} != {A, B}:
                continue
            a, rest = fac
            bA = next(b for s, e, b in rest if s == A and e == 1.0) if all(
                e == 1.0 for _, e, _ in rest) else None
            if bA is None:
                continue
            bB = next(b for s, e, b in rest if s == B)
            vmax = self.cval(t1) / bA
            i2 = self.take(B, lambda t: self.is_shape(t, {B: 1.0}, {D: -1.0}) and
                           _close(-self.cval(t) / bB, vmax, 1e-7))
            i3 = self.take(A, lambda t: self.is_shape(t, {A: 1.0}, {D: -1.0}) and
                           self.ratio(t, t1)[0] < 0)
            if not (i2 and i3):
                continue
            r = -self.ratio(i3[0], t1)[0]
            i4 = self.take(A, lambda t: self.is_shape(t, {B: 1.0}, {D: -1.0}) and
                           _close(self.ratio(t, i2[0])[0], -r, 1e-7))
            if not i4 or a <= 0:
                continue
            self._use(i1, i2, i3, i4)
            self.add_block("cell_entry", name=B, incoming={"external": A},
                           options={"transport": MembraneSpecNames.FACILITATED},
                           params={"Vmax": vmax, "K_out": a / bA,
                                   "K_in": a / bB, "volRatio": r})
            return True
        return False

    def _binding(self, C):
        """Kinetic complex formation, n1 A + n2 B <-> C:
        C += kon A^n1 B^n2 - koff C, A -= n1 (same), B -= n2 (same)."""
        for item in self.pool[C]:
            t = item[0]
            _, _, sp, other = self.split(t)
            if (item[1] or other or C in sp or not 1 <= len(sp) <= 2
                    or t[0] <= 0 or any(e <= 0 for e in sp.values())):
                continue
            reactants = list(sp.items())
            cons = []
            for R, n in reactants:
                it = self.take(R, lambda u: self.same(u, t, -n, loose=True))
                if not it:
                    break
                cons.append(it)
            if len(cons) != len(reactants):
                continue
            # Dissociation (optional)
            koff, off_items = 0.0, []
            for cand in self.pool[C]:
                if cand[1] or cand is item or not self.is_shape(cand[0], {C: 1.0}) \
                        or cand[0][0] >= 0:
                    continue
                back = [self.take(R, lambda u: self.same(u, cand[0], -n, loose=True))
                        for R, n in reactants]
                if all(back):
                    koff, off_items = -self.cval(cand[0]), [cand] + back
                    break
            if len(reactants) == 1 and reactants[0][1] == 1.0 and not off_items:
                continue                 # A -> C: a conversion (Catalysis)
            self._use(item, *cons, *off_items)
            inc = {"species 1": reactants[0][0]}
            params = {"n1": reactants[0][1], "kon": self.cval(t), "koff": koff}
            if len(reactants) == 2:
                inc["species 2"] = reactants[1][0]
                params["n2"] = reactants[1][1]
            self.add_block("binding", name=C, incoming=inc, params=params,
                           options={"mode": BindingNames.KINETIC})

    def _catalysis(self, P):
        """Catalysis into P (enzyme E, substrate S consumed):
        Michaelis-Menten kcat E S/(Km+S), mass action kcat E S, or kcat E."""
        for item in self.pool[P]:
            t = item[0]
            _, _, sp, other = self.split(t)
            if item[1] or P in sp or t[0] <= 0 or any(e != 1.0 for e in sp.values()):
                continue
            if len(sp) == 2 and len(other) == 1:
                (D, x), = other.items()
                mm = self.two_term(D) if x == -1.0 else None
                if not mm or mm[1][0][1] != 1.0 or mm[1][0][0] not in sp:
                    continue
                S = mm[1][0][0]
                E = next(s for s in sp if s != S)
                a, ((_, _, b),) = mm
                cons = self.take(S, lambda u: self.same(u, t, -1.0))
                if not cons or a <= 0 or b == 0:
                    continue
                self._use(item, cons)
                self.add_block("catalysis", name=P,
                               incoming={"enzyme": E, "substrate": S},
                               options={"kinetics": "Michaelis-Menten"},
                               params={"kcat": self.cval(t) / b, "Km": a / b})
            elif len(sp) == 2 and not other:
                for S in sp:
                    E = next(s for s in sp if s != S)
                    cons = self.take(S, lambda u: self.same(u, t, -1.0))
                    if cons:
                        self._use(item, cons)
                        self.add_block("catalysis", name=P,
                                       incoming={"enzyme": E, "substrate": S},
                                       options={"kinetics": "mass action"},
                                       params={"kcat": self.cval(t)})
                        break
            elif len(sp) == 1 and not other:
                (E, _), = sp.items()
                self._use(item)
                self.add_block("catalysis", name=P, incoming={"enzyme": E},
                               params={"kcat": self.cval(t)})

    def _hill(self, t):
        """beta * H_rep * H_act -> (beta, rep, act), rep/act = (R, K, n)."""
        _, _, sp, other = self.split(t)
        sp = dict(sp)
        beta, rep, act = self.cval(t), None, None
        for D, x in other.items():
            h = self.two_term(D) if x == -1.0 else None
            if not h:
                return None
            a, ((R, n, b),) = h
            if a <= 0 or b <= 0 or n <= 0:
                return None
            K = (a / b) ** (1.0 / n)
            if R in sp and _close(sp[R], n):
                if act:
                    return None
                del sp[R]
                act, beta = (R, K, n), beta / b
            else:
                if rep:
                    return None
                rep, beta = (R, K, n), beta / a
        if sp:
            return None
        return beta, rep, act

    def _single(self, X):
        """Terms of one species alone: Degradation, Production, supplies."""
        external = self.kind[X] == "external"
        if external:
            self._sine(X)
        for item in self.pool[X]:
            if item[1]:
                continue
            t = item[0]
            _, _, sp, other = self.split(t)
            if sp == {X: 1.0} and not other:
                self._use(item)
                self.add_block("degradation", target=X, incoming={"target": X},
                               params={"delta": -self.cval(t)})
            elif not external:
                h = self._hill(t)
                if not h:
                    continue
                beta, rep, act = h
                self._use(item)
                if not rep and not act:
                    self.add_block("production", name=X, params={"alfa": beta})
                    continue
                inc, params = {}, {"beta": beta}
                if rep:
                    inc["repression"] = rep[0]
                    params.update(K_rep=rep[1], n_rep=rep[2])
                if act:
                    inc["activation"] = act[0]
                    params.update(K_act=act[1], n_act=act[2])
                self.add_block("production", name=X, incoming=inc, params=params)
            elif not sp:
                supply = self._supply(t, other)
                if supply:
                    self._use(item)
                    mode, params = supply
                    self.add_block("extracellular", name=X, params=params,
                                   options={"input": mode})

    def _time_rate(self, atom, fname):
        """For exp(w t) / sin(w t): w, or None."""
        if atom[0] != "f" or atom[1] != fname:
            return None
        arg = self.expand(atom[2][2][0])
        if len(arg) != 1:
            return None
        _, _, sp, other = self.split(arg[0])
        if sp or other != {("t",): 1.0}:
            return None
        return self.cval(arg[0])

    def _supply(self, t, other):
        X = ExtracellularNames
        k = self.cval(t)
        if not other:
            return X.CONSTANT, {"k": k}
        if len(other) != 1:
            return None
        (a, x), = other.items()
        if x != 1.0:
            return None
        if a == ("t",):
            return X.RAMP, {"k": k}
        w = self._time_rate(a, "exp")
        if w is not None and w < 0:
            return X.DECAY, {"k": k, "tau": -1.0 / w}
        if a[0] == "f" and a[1] == "piecewise":
            pulse = self._pulse(a[2])
            if pulse:
                v, on, off = pulse
                return X.PULSE, {"k": k * v, "t_on": on, "t_off": off}
        return None

    def _pulse(self, pw):
        """piecewise(v, t_on <= t < t_off, 0) -> (v, t_on, t_off)."""
        pieces, other = pw[1], pw[2]
        if len(pieces) != 1 or _has_var(other) or self.const_value(other) != 0:
            return None
        value, cond = pieces[0]
        if _has_var(value) or cond[0] != "op" or cond[1] != "and" or len(cond[2]) != 2:
            return None
        lo = hi = None
        for c in cond[2]:
            if c[0] != "op" or c[1] not in ("geq", "gt", "leq", "lt") or len(c[2]) != 2:
                return None
            a, b = c[2]
            op = c[1]
            if b == ("time",) and not _has_var(a):        # a op t -> t op' a
                a, b = b, a
                op = {"geq": "leq", "gt": "lt", "leq": "geq", "lt": "gt"}[op]
            if a != ("time",) or _has_var(b):
                return None
            if op in ("geq", "gt"):
                lo = self.const_value(b)
            else:
                hi = self.const_value(b)
        if lo is None or hi is None or not lo < hi:
            return None
        return self.const_value(value), lo, hi

    def _sine(self, X):
        """k (1 + sin(2 pi t / T)): a constant k plus k sin(w t)."""
        for item in self.pool[X]:
            t = item[0]
            _, _, sp, other = self.split(t)
            if item[1] or sp or len(other) != 1:
                continue
            (a, x), = other.items()
            w = self._time_rate(a, "sin") if x == 1.0 else None
            if not w:
                continue
            k = self.cval(t)
            base = self.take(X, lambda u: not self.split(u)[2] and not self.split(u)[3]
                             and _close(self.cval(u), k, 1e-7))
            if not base:
                continue
            self._use(item, base)
            self.add_block("extracellular", name=X,
                           options={"input": ExtracellularNames.SINE},
                           params={"k": k, "T_period": 2 * math.pi / w,
                                   "sin_range": 1.0})

    # --- text of a term (for the warnings) -------------------------------
    def expr_text(self, e):
        kind = e[0]
        if kind == "num":
            return _num(e[1])
        if kind == "time":
            return "t"
        if kind == "x":
            return e[1]
        if kind == "p":
            return self.const_names.get(e, e[1])
        if kind == "pw":
            return "piecewise(...)"
        name, args = e[1], [self.expr_text(a) for a in e[2]]
        sym = {"plus": " + ", "minus": " - ", "times": "*", "divide": "/",
               "power": "^"}.get(name)
        if sym and len(args) > 1:
            return "(" + sym.join(args) + ")"
        if name == "minus":
            return f"-{args[0]}"
        return f"{name}({', '.join(args)})"

    def atom_text(self, a):
        k = a[0]
        if k == "x":
            return a[1]
        if k == "p":
            return self.const_names.get(a, a[1])
        if k == "t":
            return "t"
        if k == "s":
            return "(" + " + ".join(self.term_text(u) for u in self.sums[a]) + ")"
        return self.expr_text(a[1] if k == "c" else a[2])

    def term_text(self, term):
        c, m = term
        num, den = [], []
        for a, x in m:
            txt = self.atom_text(a)
            p = abs(x)
            part = txt if p == 1 else f"{txt}^{_num(p)}"
            (num if x > 0 else den).append(part)
        head = [] if c == 1 and num else [_num(c)]
        if c == -1 and num:
            head, num[0] = [], "-" + num[0]
        text = "*".join(head + num) or "1"
        if den:
            text += "/" + ("*".join(den) if len(den) == 1 else "(" + "*".join(den) + ")")
        return text

    # --- 5. the circuit ---------------------------------------------------
    def _build_graph(self):
        descs = list(self.blocks)
        names = {d["name"] for d in descs if d["name"]}
        init = {self.sp_name[s]: sp["init"] for s, sp in self.species.items()}
        for X in self.order:
            if self.kind[X] == "external":
                exts = [d for d in descs if d["key"] == "extracellular" and d["name"] == X]
                if not exts:
                    descs.append({"key": "extracellular", "name": X, "target": None,
                                  "params": {}, "incoming": {},
                                  "options": {"input": ExtracellularNames.BOLUS}})
                    exts = [descs[-1]]
                for i, d in enumerate(exts):
                    d["params"]["ext0"] = init[X] if i == 0 else 0.0
            elif X not in names:
                # Something must declare the species: a zero production
                descs.append({"key": "production", "name": X, "target": None,
                              "params": {"alfa": 0.0}, "incoming": {},
                              "options": {}})
                self.warn(f"`{X}` is not produced by anything: it gets a "
                          f"*Production* with `alfa = 0` so it exists on the "
                          f"board.")

        nodes = [self._make_node(i + 1, d) for i, d in enumerate(descs)]

        # Declarer of every species (its output pins feed the links)
        declarer = {}
        for key in _DECLARER_ORDER:
            for n in nodes:
                if n["key"] == key and n["name"] and n["name"] not in declarer:
                    declarer[n["name"]] = n

        edges, probes = [], []
        for n in list(nodes):
            spec = BLOCKS[n["key"]]
            roles_in = dict(spec.inputs)
            for pin, sp in n["incoming"].items():
                src = declarer.get(sp)
                if src is None:
                    continue
                src_pin = "deg" if n["key"] == "degradation" else _MAIN_OUT[src["key"]]
                if src is n:
                    # A block cannot be linked to itself: through a probe
                    probe = self._make_node(len(nodes) + 1, {
                        "key": "probe", "name": None, "target": sp,
                        "params": {}, "options": {}, "incoming": {"in": sp}})
                    nodes.append(probe)
                    probes.append((probe, n))
                    edges.append(self._edge(src, src_pin, probe, "in", sp))
                    edges.append(self._edge(probe, "out", n, pin, sp, roles_in[pin]))
                else:
                    edges.append(self._edge(src, src_pin, n, pin, sp, roles_in[pin]))

        for n in nodes:
            spec = BLOCKS[n["key"]]
            carried = n["name"] or (n["incoming"].get("in") if n["is_probe"] else None)
            if carried:
                n["outgoing"] = {pin: carried for pin, _ in spec.outputs}

        self._labels(nodes)

        species = []
        for X in self.order:
            species.append({"name": X,
                            "compartment": self.kind[X],
                            "declared_by": [n["id"] for n in nodes if n["name"] == X]})
        name = (self.model.get("name") or self.model.get("id") or "").strip() or None
        return {
            "version": 1,
            "name": name,
            "nodes": nodes,
            "edges": edges,
            "species": species,
            "species_names": list(self.order),
            "initials": {X: float(init[X]) for X in self.order
                         if self.kind[X] == "internal"},
            "sim": {"solver": "RK4", "dt": 0.05, "t_end": 0.0,
                    "speed": "1x (real)"},
            "layout": self._layout(nodes, probes),
        }

    def _make_node(self, nid, d):
        spec = BLOCKS[d["key"]]
        options = {o.key: o.choices[o.default] for o in spec.options}
        options.update(d.get("options") or {})
        return {
            "id": nid, "key": spec.key, "label": spec.label,
            "name": d.get("name"),
            "species_label": d.get("name") or d.get("target"),
            "compartment": spec.compartment,
            "is_probe": bool(spec.is_probe), "is_custom": bool(spec.is_custom),
            "eq": None, "options": options,
            "params": {}, "param_values": {}, "param_labels": {},
            "incoming": dict(d.get("incoming") or {}), "outgoing": {},
            "pins": {"inputs": [[p, r] for p, r in spec.inputs],
                     "outputs": [[p, r] for p, r in spec.outputs]},
            "_raw": dict(d.get("params") or {}),
        }

    @staticmethod
    def _edge(src, src_pin, dst, dst_pin, species, dst_role=None):
        src_roles = dict(BLOCKS[src["key"]].outputs)
        dst_roles = dict(BLOCKS[dst["key"]].inputs)
        return {"src": src["id"], "src_pin": src_pin.replace(" ", "_"),
                "src_role": src_roles[src_pin], "species": species,
                "dst": dst["id"], "dst_pin": dst_pin.replace(" ", "_"),
                "dst_role": dst_role or dst_roles[dst_pin]}

    @staticmethod
    def _labels(nodes):
        """Parameter labels like the board's (delta_A, K_rep_A_B), unique."""
        pairs = []
        for n in nodes:
            spec = BLOCKS[n["key"]]
            for pname in spec.needed_params(n["options"], set(n["incoming"])):
                label = f"{pname}_{n['species_label'] or '?'}"
                pin = _PARAM_PIN.get((n["key"], pname))
                if pin:
                    label += f"_{n['incoming'].get(pin) or '?'}"
                pairs.append((n, pname, label))
        counts = {}
        for _, _, label in pairs:
            counts[label] = counts.get(label, 0) + 1
        seen = {}
        for n, pname, label in pairs:
            if counts[label] > 1:
                seen[label] = seen.get(label, 0) + 1
                label = f"{label}_{seen[label]}"
            spec = BLOCKS[n["key"]]
            p = next(p for p in spec.params if p.name == pname)
            value = float(n["_raw"].get(pname, p.default))
            n["params"][pname] = {"value": value, "min": min(p.min, value),
                                  "max": max(p.max, value), "label": label}
            n["param_values"][label] = value
            n["param_labels"][pname] = label
        for n in nodes:
            n.pop("_raw", None)

    def _layout(self, nodes, probes):
        """One column per species: the block declaring it on top, its other
        terms below, Degradation last (collapsed)."""
        col = {X: i for i, X in enumerate(self.order)}
        rank = {"production": 0, "extracellular": 0, "binding": 1,
                "catalysis": 2, "cell_entry": 3, "export": 3, "probe": 4,
                "degradation": 5}
        probe_home = {p["id"]: n for p, n in probes}
        rows = {}
        out = {}
        for n in sorted(nodes, key=lambda n: rank.get(n["key"], 9)):
            home = n["species_label"]
            if n["is_probe"]:
                home = probe_home[n["id"]]["species_label"]
            c = col.get(home, len(self.order))
            r = rows.get(c, 0)
            rows[c] = r + 1
            out[n["id"]] = {"key": n["key"],
                            "title": n["species_label"] if n["key"] == "degradation"
                            else n["label"],
                            "pos": [80 + 320 * c, 60 + 210 * r],
                            "collapsed": n["key"] == "degradation",
                            "hint": "", "eq": None}
        return {"nodes": out, "padding": [10, 8]}

    # --- 6. numerical check -------------------------------------------------
    def _verify(self, graph):
        """Compile the circuit and compare its derivatives with the SBML
        ones (minus the ignored terms) at a few random states."""
        try:
            model = compile_model(copy.deepcopy(graph))
            rates, _ = model_equations(model)
        except Exception as exc:
            self.warn(f"The imported circuit does not compile: {exc}")
            return
        rng = random.Random(7)
        bad_read, bad_blocks = set(), set()
        for _ in range(4):
            t = rng.uniform(0.3, 9.7)
            xs = {X: rng.uniform(0.2, 2.0) for X in self.order}
            env = dict(self.consts)
            env.update({("x", X): v for X, v in xs.items()})
            values = {k: p.value for k, p in model.params_dict.items()}
            values.update(xs)
            values.update({k: model.variables[k].value for k in model.algebraic_dict})
            for X in self.order:
                terms = [it[0] for it in self.pool[X]]
                vals = [self.term_val(u, env, t) for u in terms]
                scale = sum(abs(v) for v in vals) + 1e-12
                raw = sum(_ev(e, env, t) for e in self.raw_derivs.get(X, []))
                if all(map(math.isfinite, vals + [raw])) and \
                        abs(raw - sum(vals)) > 1e-6 * max(scale, abs(raw)):
                    bad_read.add(X)
                want = sum(v for v, it in zip(vals, self.pool[X]) if it[1])
                try:
                    got = evaluate(rates[X], values, t) if X in rates else 0.0
                except (ZeroDivisionError, OverflowError, KeyError, ValueError):
                    continue
                if math.isfinite(want) and math.isfinite(got) and \
                        abs(got - want) > 1e-6 * scale:
                    bad_blocks.add(X)
        for X in sorted(bad_read):
            self.warn(f"d{X}/dt could not be expanded exactly; check it "
                      f"against the original model.")
        for X in sorted(bad_blocks - bad_read):
            self.warn(f"The blocks do not reproduce d{X}/dt exactly; check "
                      f"it against the original model.")

