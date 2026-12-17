"""DialysisLifeline V2: reliability-aware planning, tested against hidden flood truth.

EVERYTHING HERE IS SIMULATED AND SYNTHETIC. Results describe performance inside
the simulator only, under invented flood, report and reliability assumptions.

Information boundary (the most important design rule)
-----------------------------------------------------
  simulation side (knows the truth)   : flood.py, observations.py, oracle.py,
                                        evaluation.py, experiments.py
  planner side (sees reports only)    : reportstore.py, reliability.py, routing.py,
                                        policies.py, allocation.py, plan.py

Planner-side modules never import simulation-side modules. tests/test_v2_leakage.py
checks this both by reading the import lines and by changing the hidden truth
while the visible reports stay identical (the plan must not change).
"""
