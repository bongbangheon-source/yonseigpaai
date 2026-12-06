from scripts.verify_mileage_final import conservative_threshold


def test_threshold_respects_spare_capacity_and_excludes_exact_boundary_ties():
    assert conservative_threshold({9: 10, 3: 5}, 16) == 1
    assert conservative_threshold({9: 10, 3: 5}, 15) == 4
    assert conservative_threshold({9: 10, 3: 5}, 5) == 10
    assert conservative_threshold({9: 3, 3: 10}, 5) == 4
