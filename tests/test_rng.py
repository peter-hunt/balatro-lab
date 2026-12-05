from __future__ import annotations

from balatro.rng import RngState, stream_key


def test_same_seed_same_draws():
    a = RngState.from_seed(7)
    b = RngState.from_seed(7)
    va, _ = a.draw_int("shuffle", 0, 1000)
    vb, _ = b.draw_int("shuffle", 0, 1000)
    assert va == vb


def test_different_root_seed_differs():
    values = {RngState.from_seed(s).draw_int("shuffle", 0, 10**9)[0] for s in range(20)}
    assert len(values) > 15


def test_counter_advances_and_state_is_immutable():
    s0 = RngState.from_seed(1)
    v1, s1 = s0.draw_int("k", 0, 10**9)
    v2, s2 = s1.draw_int("k", 0, 10**9)
    assert v1 != v2
    assert s0.counters == {}
    assert s2.counters == {"k": 2}


def test_streams_are_independent():
    base = RngState.from_seed(3)
    # Drawing from "shop" must not change what "shuffle" produces.
    _, after_shop = base.draw_int("shop/ante=1", 0, 10)
    _, after_shop = after_shop.draw_int("shop/ante=1", 0, 10)
    items = tuple(range(20))
    fresh, _ = base.shuffle("shuffle/ante=1", items)
    interleaved, _ = after_shop.shuffle("shuffle/ante=1", items)
    assert fresh == interleaved


def test_shuffle_is_a_permutation():
    items = tuple(range(52))
    shuffled, _ = RngState.from_seed(11).shuffle("shuffle", items)
    assert sorted(shuffled) == list(items)
    assert shuffled != items


def test_draw_index_bounds():
    state = RngState.from_seed(5)
    for _ in range(200):
        v, state = state.draw_index("k", 3)
        assert 0 <= v < 3


def test_stream_key_is_canonical():
    assert stream_key("shuffle", round=1, ante=2) == "shuffle/ante=2/round=1"
