from pathlib import Path

import pytest

from cCompiler import read_circuit_json
from cEngine import Engine

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "examples"

# Values at t = 30 (600 steps of dt = 0.05, RK4)
REFERENCE = [
    ("inducible_gfp.json",    "GFP",  8.926481210651461),
    ("toggle_switch.json",    "A",    3.3640554952301143),
    ("Biocontention_v1.json", "Resv", 12.958796130856394),
]

def run(file, steps=600, dt=0.05, **params):
    engine = Engine(read_circuit_json(EXAMPLES / file)) # build the engine/model
    assert engine.error is None, engine.error
    for label, value in params.items(): # Set the parameters to the saved values
        engine.set_param(label, value)

    for _ in range(steps):
        engine.step(dt)
    assert engine.error is None, engine.error
    return engine

@pytest.mark.parametrize("file, species, expected", REFERENCE)
def test_example_gives_known_value(file, species, expected):
    engine = run(file)
    assert engine.t == pytest.approx(30.0)
    assert engine.value(species) == pytest.approx(expected, rel=1e-6)

def test_set_param_changes_the_result():
    base = run("inducible_gfp.json").value("GFP")
    changed = run("inducible_gfp.json", K_act_GFP_AHLin=0.5).value("GFP")
    assert changed != pytest.approx(base, rel=1e-3)
