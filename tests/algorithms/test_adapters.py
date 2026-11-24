import json
import os
import subprocess
import sys
import time
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import URL, create_engine

from app.algorithms.composition_adapter import (
    bill_of_materials,
    calculate_color,
    color_model,
    compute_product,
    read_library,
    spot_check,
    stale_refs,
)
from app.algorithms.engine_adapter import (
    EngineInputError,
    evaluate_en,
    reading,
    recommend_en,
)
from app.algorithms.execution import AlgorithmPool
from app.algorithms.public_projection import public_reading, public_recommendations
from app.algorithms.reference import ENGINE_NAME, VENDOR
from app.core.logging import RedactingFilter

SIMPLE = {"wood": 100, "fire": 0, "earth": 0, "metal": 0, "water": 0}


def assert_vector(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key, value in expected.items():
            assert_vector(actual[key], value)
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for value, wanted in zip(actual, expected, strict=True):
            assert_vector(value, wanted)
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, abs=0.01, rel=0)
    else:
        assert actual == expected


def test_reference_reading_adapter_against_all_311_cases():
    vectors = VENDOR / ENGINE_NAME / "tests" / "vectors_v1.3.0.json"
    data = json.loads(vectors.read_text(encoding="utf-8"))
    assert len(data["cases"]) == 311
    for case in data["cases"]:
        args = case["birth"], case["when_utc"], case.get("custom_basis")
        if case.get("expected_error"):
            with pytest.raises(EngineInputError):
                reading(*args)
            continue
        result = reading(*args)
        expected = case["expected"]
        assert_vector(
            result,
            {
                key: value
                for key, value in expected.items()
                if not key.startswith("recommend_")
            },
        )
        tiers = result["judgement"]["tiers_exclusion"]
        for name, demand in (
            ("natal", result["natal_demand"]),
            ("current", (result["current_demand"] or {}).get("composition")),
        ):
            target = expected.get(f"recommend_{name}")
            if demand is not None and target is not None:
                assert recommend_en(tiers, demand, data["products"]) == target


def test_reject_invalid_product_or_birth_without_value_in_error():
    tiers = {**dict.fromkeys(SIMPLE, "xi"), "wood": "yong"}
    result = evaluate_en(
        tiers, SIMPLE, {key: Decimal(value) for key, value in SIMPLE.items()}
    )
    assert result["fit"] == 100
    with pytest.raises(EngineInputError):
        evaluate_en(dict.fromkeys(SIMPLE, "xi"), SIMPLE, SIMPLE)
    with pytest.raises(EngineInputError) as error:
        evaluate_en(tiers, SIMPLE, {**SIMPLE, "wood": float("nan")})
    assert error.value.code == "composition_invalid"
    with pytest.raises(EngineInputError) as error:
        reading({"time_precision": "unknown"})
    assert error.value.code == "time_unknown"


def test_public_projection_omits_internal_reading_fields_and_scores():
    current = {
        "composition": SIMPLE,
        "valid_until": "2027-01-01",
        "period_pressure": 90,
        "dayun": "stem",
    }
    result = {
        "mode": "exact",
        "no_recommendation": False,
        "chart": {
            "pillars": ["a"],
            "birth_utc": "private",
            "dayun": {"start_date": "private"},
        },
        "chart_composition": {"center": {**SIMPLE, "internal": 9}},
        "judgement": {
            "tiers_display": {"wood": "uncertain"},
            "tiers_exclusion": {"wood": "ji"},
        },
        "natal_demand": SIMPLE,
        "current_demand": current,
        "candidates": {"count": 2},
    }
    projected = public_reading(result)
    assert projected["chart"] == {"pillars": ["a"]}
    assert projected["judgement"] == {"tiers_display": {"wood": "uncertain"}}
    assert projected["current_demand"] == {
        "composition": SIMPLE,
        "valid_until": "2027-01-01",
        "dayun": "stem",
    }
    assert projected["chart_composition"]["center"] == SIMPLE
    assert "candidates" not in projected
    assert public_recommendations(
        {
            "ranked": [{"sku": "A", "fit": 32}],
            "zero_fit": [],
            "excluded": [{"sku": "B", "ji_load": 50}],
        }
    ) == {"ranked": ["A"], "zero_fit": [], "excluded": ["B"]}


def test_color_adapter_reuses_reference_and_converts_only_keys():
    sample = [[20.1, 21.2, 22.3]]
    result = calculate_color(sample, ["red"])
    assert result["code_version"] == "1.1.2"
    assert set(result["composition"]) == set(SIMPLE)
    assert sum(result["composition"].values()) == pytest.approx(100)
    assert result["layers"][0]["color"] == "red"
    assert color_model() is color_model()
    assert not spot_check(sample, sample)["suggest_new_swatch"]
    with pytest.raises(ValueError, match="finite"):
        calculate_color([[float("inf"), 21.2, 22.3]], ["red"])


def test_swatch_spot_check_threshold_is_independent_of_color_calculation():
    # Colour specification v1.4.3 §VI. A spot check advises without altering the swatch.
    original = [[20.1, 21.2, 22.3]]
    check = [[40.2, 42.4, 44.6]]
    before = calculate_color(original, ["red"])

    default = spot_check(original, check)
    assert default["threshold"] == 5
    assert default["suggest_new_swatch"]

    at_threshold = spot_check(original, check, threshold=default["max_delta_e"])
    assert at_threshold["delta_e"] == default["delta_e"]
    assert not at_threshold["suggest_new_swatch"]
    assert calculate_color(original, ["red"]) == before


def test_pool_replaces_timed_out_worker(caplog):
    pool = AlgorithmPool(timeout=0.25)
    try:
        original = pool.run(os.getpid)
        assert original != os.getpid()
        with pytest.raises(EngineInputError) as error:
            pool.run(time.sleep, 2)
        assert error.value.code == "engine_timeout"
        (record,) = [
            record
            for record in caplog.records
            if record.name == "app.algorithms.execution"
        ]
        assert RedactingFilter().filter(record)
        assert record.getMessage() == "algorithm.pool_timeout"
        assert record.args == ()
        assert pool.run(os.getpid) != original
    finally:
        pool.close()


def test_optimized_python_is_rejected_before_import():
    result = subprocess.run(
        [
            sys.executable,
            "-O",
            "-c",
            "from app.algorithms.reference import require_unoptimized; require_unoptimized()",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "requires Python assertions" in result.stderr


def test_four_database_libraries_and_cache_invalidation(database):
    config = conninfo_to_dict(database)
    engine = create_engine(
        URL.create(
            "postgresql+psycopg",
            username="role_admin",
            host=config["host"],
            port=int(config["port"]),
            database=config["dbname"],
        ),
        hide_parameters=True,
    )
    component = uuid4().hex
    with psycopg.connect(database, user="postgres", autocommit=True) as connection:
        color_no = uuid4().hex
        connection.execute(
            "INSERT INTO swatches (swatch_no, samples_xyz, input_levels, composition) "
            "VALUES (%s, '[[1,2,3]]', '[\"red\"]', %s::jsonb)",
            (color_no, json.dumps({**SIMPLE, "wood": 0, "fire": 100})),
        )
        tag = connection.execute(
            "INSERT INTO tags (dimension, name) VALUES ('material', %s) RETURNING id",
            (component,),
        ).fetchone()[0]
        revision = connection.execute(
            "INSERT INTO tag_versions (tag_id, revision, wood, fire, earth, metal, water) "
            "VALUES (%s, 4, 100, 0, 0, 0, 0) RETURNING id",
            (tag,),
        ).fetchone()[0]
        connection.execute(
            "UPDATE tags SET current_version_id=%s WHERE id=%s", (revision, tag)
        )
        component_id = connection.execute(
            "INSERT INTO components (component_no, name, dimension_refs) VALUES (%s, %s, %s::jsonb) RETURNING id",
            (
                component,
                component,
                json.dumps({"color": [[color_no, 1]], "material": [[str(tag), 1]]}),
            ),
        ).fetchone()[0]
        material = connection.execute(
            "INSERT INTO materials (component_id, specification, unit) VALUES (%s, '{}', 'each') RETURNING id",
            (component_id,),
        ).fetchone()[0]
        preset = connection.execute(
            "INSERT INTO presets (name) VALUES (%s) RETURNING id", (component,)
        ).fetchone()[0]
        preset_revision = connection.execute(
            "INSERT INTO preset_versions (preset_id, revision, slots) VALUES "
            '(%s, 2, \'[{"slot":"main","share":100,"dims":{"color":1}}]\') RETURNING id',
            (preset,),
        ).fetchone()[0]
        connection.execute(
            "UPDATE presets SET current_version_id=%s WHERE id=%s",
            (preset_revision, preset),
        )

        try:
            first = read_library(engine)
            assert read_library(engine).version == first.version
            assert first.rows["presets"][-1]["revision"] == 2
            product = {
                "parts": [
                    {
                        "component": component,
                        "share": 100,
                        "dims": {"color": 1, "material": 1},
                        "material": material,
                        "quantity": 3,
                    }
                ]
            }
            result = compute_product(first, product)
            assert result["composition"] == {**SIMPLE, "wood": 50, "fire": 50}
            assert bill_of_materials(first, product)["items"][0]["quantity"] == 3
            assert not stale_refs(first, result["record"]["references"])
            next_revision = connection.execute(
                "INSERT INTO tag_versions (tag_id, revision, wood, fire, earth, metal, water) "
                "VALUES (%s, 5, 0, 0, 100, 0, 0) RETURNING id",
                (tag,),
            ).fetchone()[0]
            connection.execute(
                "UPDATE tags SET current_version_id=%s, version=version+1 WHERE id=%s",
                (next_revision, tag),
            )
            second = read_library(engine)
            assert first.version != second.version
            assert stale_refs(second, result["record"]["references"]) == [
                {
                    "kind": "tag",
                    "ref": str(tag),
                    "used_revision": 4,
                    "current_revision": 5,
                }
            ]
            assert compute_product(second, product)["composition"] == {
                **SIMPLE,
                "wood": 0,
                "fire": 50,
                "earth": 50,
            }
        finally:
            engine.dispose()
