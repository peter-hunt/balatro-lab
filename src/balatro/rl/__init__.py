"""Simulation policies, the observation encoder, the action codec and the RL environment.

Everything here sits on top of the engine (`balatro.engine`). The engine never imports this
package, and nothing here is needed to play the game. No ML library is a dependency: the
Gymnasium wrapper subclasses `gymnasium.Env` only when gymnasium can be imported.

Modules:
    policies.py   StatePolicy (first, random, greedy) and IndexPolicy (the RL hook)
    runner.py     multi-ante runs with a stop rule, and per-ante stats (used by `balatro sim`)
    encoder.py    RunState -> fixed-length list of floats
    codec.py      Action <-> index table, and the mask from legal actions
    env.py        BalatroEnv: reset / step / action_mask
"""
