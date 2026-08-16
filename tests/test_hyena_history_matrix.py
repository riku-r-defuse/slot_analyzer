from __future__ import annotations

from slot_analyzer.hyena_manual_ext import HISTORY_CATEGORY_KEYS


def test_history_combo_matrix_has_36_cells() -> None:
    from slot_analyzer.hyena_rules import load_hyena_rules

    cfg = load_hyena_rules()
    matrix = cfg["machines"]["million_god_kiseki"]["history_combo_matrix"]
    assert set(matrix) == set(HISTORY_CATEGORY_KEYS)
    for row in matrix.values():
        assert set(row) == set(HISTORY_CATEGORY_KEYS)
        assert len(row) == 6
