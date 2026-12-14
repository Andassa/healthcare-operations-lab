from healthcare_lab.analytics.olap import build_reference_fixture, verify_reference_matrix


def test_reference_matrix_totals():
    df = build_reference_fixture()
    checks = verify_reference_matrix(df)
    assert checks["passed"]
    assert checks["total_X"] == 360
    assert checks["total_Y"] == 195
    assert checks["total_Z"] == 65
    assert checks["total_A"] == 185
    assert checks["total_B"] == 200
    assert checks["total_C"] == 235
