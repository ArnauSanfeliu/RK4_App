"""From the designer graph to the model's list of operations.

This module is the border between the DESIGN (a dict of nodes and edges,
as produced by `BlackboardTab.export_graph()` or stored in a .json file)
and the ENGINE (`cModel.Model` and its `step_list` of cBareBones operators):

  - reading and writing the circuit .json
  - graph queries: which terms go to which derivative
    (`species_contributions`), which probes exist (`probe_map`)
  - compiling: `populate_model` declares variables, parameters and probes;
    `compile_graph` calls every BlockSpec.compile() to stack its operators.

No dearpygui here: the chain cBlocks -> cCompiler -> cEngine runs headless.

The caller of `compile_graph` passes three callbacks (`combine`, `finish`,
`probe`) that decide what goes between terms and at the end of each
derivative, so this module knows nothing about solvers.
"""

import json
import os
import re
from itertools import groupby

from cBlocks import BLOCKS, BlockCtx
# Only the operators needed by the rapid equilibrium (store the flux into a
# complex and share it among its reactants); the rest come from callbacks.
from cBareBones import Op_get, Op_prod, Op_set

# Default simulation settings (Animation tab); used by graphs without "sim".
DEFAULT_SIM = {
    "solver": "RK4",       # "RK4" or "Euler"
    "dt": 0.05,            # integration step, in model time units
    "t_end": 0.0,          # the run pauses at this time (0 = never)
    "speed": "1x (real)",  # starting speed on the results screen
}

# Version of the .json format, so readers can handle old files.
GRAPH_FORMAT_VERSION = 1


# ======================================================================
# THE .JSON: WRITING AND READING
# ======================================================================
def write_circuit_json(graph, path):
    """Write an exported graph to disk as indented, human-readable JSON."""
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(graph, fh, indent=2, ensure_ascii=False, sort_keys=False)
    return path


def read_circuit_json(path):
    """Read a circuit .json and return it as a dict (see normalize_graph)."""
    with open(path, "r", encoding="utf-8") as fh:
        try:
            graph = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: not valid JSON ({exc}).")
    return normalize_graph(graph, path)


def read_circuit(path):
    """Read a circuit from a .json or an SBML file (detected by content)."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = fh.read(256).lstrip()
    if head.startswith("<"):
        from cSBML import read_sbml
        return read_sbml(path)
    return read_circuit_json(path)


def normalize_graph(graph, path="circuit"):
    """Check a circuit dict and complete it.

    Checks the essentials (an object with "nodes", known block types, edges
    pointing to existing nodes) and fills in missing optional fields, so
    old or hand-written files keep working. Raises ValueError with a
    human-readable message.
    """
    if not isinstance(graph, dict):
        raise ValueError(f"{path}: the file is not a circuit (expected an object).")
    if "nodes" not in graph:
        raise ValueError(f"{path}: no 'nodes' key; this is not a circuit file.")

    version = graph.get("version", 0)
    if version > GRAPH_FORMAT_VERSION:
        raise ValueError(f"{path}: format version {version}, but this build "
                         f"only understands up to {GRAPH_FORMAT_VERSION}.")

    graph.setdefault("edges", [])
    graph.setdefault("species", [])
    graph.setdefault("initials", {})
    graph.setdefault("sim", dict(DEFAULT_SIM))
    graph.setdefault("name", None)
    graph.setdefault("version", GRAPH_FORMAT_VERSION)

    seen_ids = set()
    for node in graph["nodes"]:
        key = node.get("key")
        if key not in BLOCKS:
            raise ValueError(f"{path}: unknown block type '{key}'.")
        if node.get("id") in seen_ids:
            raise ValueError(f"{path}: duplicated node id {node.get('id')}.")
        seen_ids.add(node.get("id"))

        node.setdefault("label", BLOCKS[key].label)
        node.setdefault("name", None)
        node.setdefault("species_label", node.get("name"))
        node.setdefault("compartment", BLOCKS[key].compartment)
        node.setdefault("is_probe", bool(BLOCKS[key].is_probe))
        node.setdefault("is_custom", bool(BLOCKS[key].is_custom))
        node.setdefault("eq", None)
        node.setdefault("options", {})
        node.setdefault("params", {})
        node.setdefault("incoming", {})
        node.setdefault("outgoing", {})
        # param_values / param_labels can be rebuilt from params
        if "param_labels" not in node:
            node["param_labels"] = {p: meta.get("label", p)
                                    for p, meta in node["params"].items()}
        if "param_values" not in node:
            node["param_values"] = {node["param_labels"].get(p, p): meta["value"]
                                    for p, meta in node["params"].items()}

    for edge in graph["edges"]:
        for field in ("src", "src_pin", "dst", "dst_pin"):
            if field not in edge:
                raise ValueError(f"{path}: an edge has no '{field}'.")
        if edge["src"] not in seen_ids or edge["dst"] not in seen_ids:
            raise ValueError(f"{path}: an edge points to a node that is not "
                             f"in the file.")

    # layout["nodes"] is keyed by the integer node id, but JSON turns keys
    # into strings ("1", "2"...). Convert them back, or load_graph would
    # not find any position.
    layout = graph.get("layout")
    if isinstance(layout, dict) and isinstance(layout.get("nodes"), dict):
        renamed = {}
        for key, value in layout["nodes"].items():
            try:
                renamed[int(key)] = value
            except (TypeError, ValueError):
                renamed[key] = value      # not an id: keep as is
        layout["nodes"] = renamed

    # Species list: accept the new format (objects) and the old one (names)
    if "species_names" not in graph:
        graph["species_names"] = [sp["name"] if isinstance(sp, dict) else sp
                                  for sp in graph["species"]]
    return graph


# ======================================================================
# FROM THE GRAPH TO THE BLOCKS
# ======================================================================
def species_contributions(graph):
    """The graph's terms grouped by destination species.

    A node can contribute to several derivatives (a Cell entry removes from
    the medium and adds inside), so the unit is the pair (node, role): ONE
    term of ONE derivative.

    Returns [(species, [(node, role)])].
    """
    pairs = []
    for node in graph.get("nodes", []):
        if node.get("is_probe"):
            continue
        spec = BLOCKS.get(node["key"])
        if spec is None:
            continue
        for species, role in spec.targets(node):
            if species:
                pairs.append((species, node, role))

    # Stable sort by species: the board order is kept within a species
    pairs.sort(key=lambda t: t[0])
    return [(sp, [(n, r) for _, n, r in grp])
            for sp, grp in groupby(pairs, key=lambda t: t[0])]


def node_context(node, model, target=None, role='main'):
    """Build the BlockCtx that this node's compile() receives."""
    return BlockCtx(
        model=model,
        species=node.get("species_label"),
        params=dict(node.get("param_values") or {}),
        raw={p: meta["value"] for p, meta in (node.get("params") or {}).items()},
        labels=dict(node.get("param_labels") or {}),
        incoming=dict(node.get("incoming") or {}),
        outgoing=dict(node.get("outgoing") or {}),
        options=dict(node.get("options") or {}),
        eq=node.get("eq") or "",
        node=node,
        target=target if target is not None else node.get("species_label"),
        role=role,
    )

def probe_key(node):
    """Species a probe reads (it comes from the incoming link)."""
    return (node.get("incoming") or {}).get("in")


def probe_nodes(graph):
    """Probes of the graph that are wired to something."""
    return [n for n in graph.get("nodes", []) if n.get("is_probe") and probe_key(n)]


# Abbreviations for automatic probe names
PROBE_ABBR = {"production": "prod", "degradation": "degr", "binding": "bind",
              "catalysis": "cat", "cell_entry": "entry", "export": "exp",
              "extracellular": "ext", "custom": "custom"}


def _probe_slug(text):
    return re.sub(r"[^A-Za-z0-9_]+", "_", text or "").strip("_")


def probe_map(graph):
    """{id of the watched node: [probe names]}, plus a list of warnings.

    Op_probe copies stack[-1], i.e. the TERM just computed, not a
    concentration: what matters is which block feeds the probe.

    The name comes from the probe title if the user renamed it, otherwise
    it is generated: probe_degr_B, probe_prod_B.
    """
    by_id = {n["id"]: n for n in graph.get("nodes", [])}

    src_of = {}
    for edge in graph.get("edges", []):
        dst = by_id.get(edge["dst"])
        if dst is not None and dst.get("is_probe") and edge.get("dst_pin") == "in":
            src_of[edge["dst"]] = edge["src"]

    out, used, warnings = {}, set(), []
    for node in graph.get("nodes", []):
        if not node.get("is_probe"):
            continue

        src_id = src_of.get(node["id"])
        if src_id is None:
            warnings.append(f"Probe {node['id']} is not wired to any block output.")
            continue
        src = by_id.get(src_id)
        if src is None or src.get("is_probe"):
            warnings.append(f"Probe {node['id']} reads another probe; nothing to measure.")
            continue
        if not src.get("species_label"):
            warnings.append(f"Probe {node['id']} watches a block with no species.")
            continue

        label = _probe_slug(node.get("label"))
        if label and label.lower() not in ("link_probe", "probe"):
            name = f"probe_{label}"
        else:
            species = (node.get("incoming") or {}).get("in") or "x"
            name = f"probe_{PROBE_ABBR.get(src['key'], src['key'])}_{species}"

        base, i = name, 2
        while name in used:
            name, i = f"{base}_{i}", i + 1
        used.add(name)
        out.setdefault(src_id, []).append(name)

    return out, warnings

# ======================================================================
# RAPID EQUILIBRIUM
# ======================================================================
# In a rapid-equilibrium binding the TOTALS of the reactants are integrated.
# The species name ("A") stays the FREE form, now an algebraic variable, so
# every block reading "A" (a Hill term, a degradation) reads the free form.
# The total is "A_tot".
TOTAL_SUFFIX = "_tot"
FLUX_PREFIX = "__flux_"


def total_name(species):
    return f"{species}{TOTAL_SUFFIX}"


def flux_name(species):
    return f"{FLUX_PREFIX}{species}"


def equilibria(graph):
    """Rapid equilibria of the graph, with the name of each total.

    [{"complex", "reactants": [(species, label of n)], "kd",
      "totals": {species: total name}, "node"}]
    """
    out = []
    for node in graph.get("nodes", []):
        spec = BLOCKS.get(node.get("key"))
        eq = spec.equilibrium(node) if spec is not None else None
        if not eq:
            continue
        eq = dict(eq)
        eq["node"] = node
        eq["totals"] = {sp: total_name(sp) for sp, _n in eq["reactants"]}
        out.append(eq)
    return out


def check_equilibria(graph):
    """Errors that prevent compiling the rapid equilibria.

    Single source of the rule: used by the diagnostics panel and by the
    compiler (in case the .json was edited by hand).
    """
    eqs = equilibria(graph)
    if not eqs:
        return []
    errors = []

    # One species, one rapid equilibrium, one role. If A were in two
    # (A + B <-> C and A + D <-> E), A_T = A + C + E couples both equations
    # and they cannot be solved block by block.
    uses = {}
    for i, eq in enumerate(eqs):
        if not eq["reactants"]:
            errors.append(f"Complex '{eq['complex']}' (rapid equilibrium) has "
                          f"no species connected.")
        uses.setdefault(eq["complex"], []).append(i)
        for sp, _n in eq["reactants"]:
            uses.setdefault(sp, []).append(i)
    for sp, where in uses.items():
        if len(where) < 2:
            continue
        if len(set(where)) == 1:
            errors.append(f"'{sp}' appears twice in the same rapid-equilibrium "
                          f"binding. For n A <-> C, connect A only to "
                          f"species 1 and set n1.")
        else:
            errors.append(f"'{sp}' takes part in more than one "
                          f"rapid-equilibrium binding. That is not supported "
                          f"yet: make one of them kinetic.")

    # Only its Binding may declare the complex (C has no equation of its own)
    names = graph.get("species_names") or []
    for eq in eqs:
        declared = sum(1 for n in graph.get("nodes", [])
                       if n.get("name") == eq["complex"])
        if declared > 1:
            errors.append(f"Complex '{eq['complex']}' is in rapid equilibrium "
                          f"and cannot be declared by another block too.")
        for sp, _n in eq["reactants"]:
            if total_name(sp) in names:
                errors.append(f"Species '{total_name(sp)}' clashes with the "
                              f"total of '{sp}'. Rename it.")
    return errors


def populate_model(graph, model):
    warnings = []
    eqs = equilibria(graph)
    complexes = {eq["complex"] for eq in eqs}
    totals = {sp: tot for eq in eqs for sp, tot in eq["totals"].items()}

    # --- Initial conditions ---
    # From blocks that declare one (Extracellular: ext0). Two blocks with the
    # same name are the same species, so their doses ADD up.
    initials = {}
    for node in graph.get("nodes", []):
        spec = BLOCKS.get(node.get("key"))
        name = node.get("name")
        if spec is None or not name:
            continue
        value = spec.initial(node)
        if value is not None:
            initials[name] = initials.get(name, 0.0) + value

    # Values typed on the Environment tab. A species with an ext0 source is
    # ruled by its block and never overwritten here.
    for name, value in (graph.get("initials") or {}).items():
        if name in initials:
            continue
        try:
            initials[name] = max(0.0, float(value))
        except (TypeError, ValueError):
            warnings.append(f"Initial value of '{name}' is not a number.")

    # --- State variables ---
    # Rapid equilibrium: the reactant is integrated as its TOTAL (the user's
    # initial value is a total) and its name becomes the algebraic free
    # form. The complex is only algebraic. The first solve_dS fills them.
    for name in graph.get("species_names", []):
        if name in complexes:
            model.add_algebraic(name)
        elif name in totals:
            model.add_var(totals[name], initials.get(name, 0.0))
            model.add_algebraic(name)
        elif name not in model.state_var_dict:
            model.add_var(name, initials.get(name, 0.0))
    for name, tot in totals.items():          # reactant declared by no block
        if tot not in model.state_var_dict:
            model.add_var(tot, initials.get(name, 0.0))
            model.add_algebraic(name)

    # --- Parameters ---
    for node in graph.get("nodes", []):
        for label, value in (node.get("param_values") or {}).items():
            if label in model.params_dict:
                warnings.append(f"Duplicated parameter '{label}'.")
                continue
            model.add_param(label, value)

    # --- Probes ---
    probes, probe_warnings = probe_map(graph)
    warnings += probe_warnings
    for names in probes.values():
        for name in names:
            model.add_probe(name, 0.0)

    # --- Single name table ---
    model.variables = (model.state_var_dict | model.params_dict
                       | model.probes_dict | model.algebraic_dict
                       | model.aux_dict)
    model.variables['t'] = model.time
    return warnings


def compile_graph(graph, model, combine=None, finish=None, probe=None):
    """Fill model.step_list. The order matters:

      1. rapid equilibria (Op_bind_eq): update C and the free forms, so
         everything after reads up-to-date values;
      2. terms acting on a rapid-equilibrium complex (e.g. a Degradation
         wired to C). C has no derivative: their sum is stored as a flux;
      3. every other derivative. The reactants of a complex also get
         n * flux (degrading C degrades its parts), and the derivative is
         written to the TOTAL, not to the free form.

    Returns {species: number of terms}.
    """
    errors = check_equilibria(graph)
    if errors:
        raise ValueError(" ".join(errors))

    populate_model(graph, model)
    probes, _ = probe_map(graph)
    eqs = equilibria(graph)
    by_complex = {eq["complex"]: eq for eq in eqs}
    totals = {sp: tot for eq in eqs for sp, tot in eq["totals"].items()}

    def emit(species, contribs):
        """Stack the terms of one species; leaves ONE value on the stack."""
        for i, (node, role) in enumerate(contribs):
            spec = BLOCKS[node["key"]]
            spec.compile(node_context(node, model, target=species, role=role))

            if probe is not None and species == node.get("species_label"):
                for name in probes.get(node["id"], ()):
                    probe(model, name)

            if i and combine is not None:
                combine(model)
        return len(contribs)

    # --- 1. Rapid equilibria ---
    for eq in eqs:
        if not eq["reactants"]:
            raise ValueError(f"Complex '{eq['complex']}' has no species connected.")
        BLOCKS[eq["node"]["key"]].compile_equilibrium(model, eq)

    groups = dict(species_contributions(graph))
    written = {}

    # --- 2. Terms on rapid-equilibrium complexes -> flux ---
    shares = {}                    # reactant -> [(flux, label of n)]
    for c, eq in by_complex.items():
        contribs = groups.pop(c, None)
        if not contribs:
            continue
        written[c] = emit(c, contribs)
        flux = flux_name(c)
        model.add_aux(flux)
        model.variables[flux] = model.aux_dict[flux]
        model.step_list.append(Op_set(model=model, name=flux))
        for sp, n in eq["reactants"]:
            shares.setdefault(sp, []).append((flux, n))

    # --- 3. Derivatives ---
    for species in sorted(set(groups) | set(shares)):
        n_terms = emit(species, groups.get(species, []))
        for flux, n in shares.get(species, ()):
            model.step_list.append(Op_get(model=model, name=flux))
            model.step_list.append(Op_get(model=model, name=n))
            model.step_list.append(Op_prod(model=model))
            if n_terms and combine is not None:
                combine(model)
            n_terms += 1
        if n_terms and finish is not None:
            finish(model, totals.get(species, species))
        written[species] = n_terms
    return written


def compile_json(path, model, combine=None, finish=None, probe=None):
    """Shortcut: read a circuit .json and compile it into `model`."""
    return compile_graph(read_circuit_json(path), model, combine=combine,
                         finish=finish, probe=probe)
