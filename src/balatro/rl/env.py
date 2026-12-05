"""BalatroEnv: a Gymnasium-style environment over the engine.

    reset(seed=None, options=None) -> (observation, info)
    step(action_index) -> (observation, reward, terminated, truncated, info)
    action_mask() -> list[bool]        True where the index is a legal action now

It subclasses gymnasium.Env only when gymnasium can be imported. Without it the class still works
with the same methods, so no ML library is needed. The observation is a list of floats (see
encoder.py); no numpy is needed either. The action space is Discrete(ACTION_COUNT) and the
observation space is a Box of OBS_SIZE, both set only when gymnasium is available.

Reward: the engine's step reward, which is score / target for a play and 0 otherwise. There is
no terminal bonus; `info` reports the outcome, the ante and the number of actions.
Stepping with a masked index raises ValueError (the mask is the contract, as in Gymnasium).
A run ends at WON or LOST (terminated), or after `max_actions` actions (truncated).
"""
from __future__ import annotations

from typing import Any

from balatro import engine
from balatro.actions import Action
from balatro.content.loader import load_content
from balatro.content.registry import ContentStore
from balatro.enums import Phase
from balatro.rl.codec import ACTION_COUNT, decode_action, has_index, mask_from_actions
from balatro.rl.encoder import OBS_SIZE, encode
from balatro.rl.runner import SIM_ACTION_CAP
from balatro.state import RunState

try:  # gymnasium is optional: the environment works without it
    import gymnasium as _gymnasium  # type: ignore[import-not-found, unused-ignore]

    _Base: Any = _gymnasium.Env
    _HAVE_GYMNASIUM = True
except ImportError:
    _Base = object
    _HAVE_GYMNASIUM = False

_TERMINAL = (Phase.WON, Phase.LOST)


class BalatroEnv(_Base):  # type: ignore[misc]  # _Base is Any when gymnasium is installed
    metadata: dict[str, Any] = {"render_modes": []}

    def __init__(
        self,
        *,
        store: ContentStore | None = None,
        deck: str | None = None,
        max_actions: int = SIM_ACTION_CAP,
        first_seed: int = 0,
    ) -> None:
        self.store: ContentStore = store if store is not None else load_content()
        self.deck = deck
        self.max_actions = max_actions
        self._next_seed = first_seed  # used by reset() when no seed is given
        self.state: RunState | None = None
        self._steps = 0
        self._legal: tuple[Action, ...] = ()
        self._mask: list[bool] = [False] * ACTION_COUNT
        self._unmappable = 0
        if _HAVE_GYMNASIUM:
            from gymnasium import spaces

            self.observation_space = spaces.Box(
                low=0.0, high=float("inf"), shape=(OBS_SIZE,), dtype=float
            )  # some levels (chips, mult) pass 1.0 after scaling, so no upper bound
            self.action_space = spaces.Discrete(ACTION_COUNT)

    # --- Gymnasium API -------------------------------------------------------------------------

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[list[float], dict[str, Any]]:
        if seed is None:
            seed = self._next_seed
            self._next_seed += 1
        self.state = engine.new_run(seed, self.store, deck=self.deck)
        self._steps = 0
        self._refresh()
        return self._observation(), self._info(engine_info={})

    def step(self, action: int) -> tuple[list[float], float, bool, bool, dict[str, Any]]:
        if self.state is None:
            raise RuntimeError("call reset() before step()")
        if self.state.phase in _TERMINAL:
            raise RuntimeError("the run has ended; call reset()")
        if not 0 <= action < ACTION_COUNT or not self._mask[action]:
            raise ValueError(f"action {action} is not legal now (see action_mask())")
        result = engine.step(self.state, self.store, decode_action(action))
        self.state = result.state
        self._steps += 1
        self._refresh()
        terminated = self.state.phase in _TERMINAL
        truncated = not terminated and self._steps >= self.max_actions
        return (
            self._observation(),
            result.reward,
            terminated,
            truncated,
            self._info(engine_info=result.info),
        )

    def action_mask(self) -> list[bool]:
        """True where an action index is legal in the current state. Empty runs have none."""
        return list(self._mask)

    # --- helpers -------------------------------------------------------------------------------

    def legal_actions(self) -> tuple[Action, ...]:
        """The legal actions for the current state that have an index (the same set as the
        mask). Legal actions outside the codec bounds are counted in info["unmappable"]."""
        return self._legal

    def _refresh(self) -> None:
        if self.state is None:
            raise RuntimeError("invariant: self.state is None")
        if self.state.phase in _TERMINAL:
            self._legal = ()
            self._mask = [False] * ACTION_COUNT
            self._unmappable = 0
            return
        legal = engine.legal_actions(self.state, self.store)
        self._mask, self._unmappable = mask_from_actions(legal)
        # Only encodable actions are offered, so the mask and legal_actions() agree.
        self._legal = tuple(action for action in legal if has_index(action))

    def _observation(self) -> list[float]:
        if self.state is None:
            raise RuntimeError("invariant: self.state is None")
        return encode(self.state)

    def _info(self, engine_info: dict[str, Any]) -> dict[str, Any]:
        if self.state is None:
            raise RuntimeError("invariant: self.state is None")
        return {
            "phase": self.state.phase.value,
            "ante": self.state.ante,
            "steps": self._steps,
            "unmappable": self._unmappable,
            "engine": engine_info,
        }
