"""Wall rule from human validation (ARGOS T1 2027): supplied wall must be equal or greater, never lower.

Rejected pairs R0082 and R3866 (SW flange, schedule 160 requested, schedule 80 supplied) and the
approved pair R3273 (schedule 80 requested, schedule 160 supplied) come from the reviewer's CSV.
"""

from pathlib import Path

import pandas as pd
import pytest

from hermes.domain.models import DataSource, HermesState, LoadedDataset
from hermes.services.reconciliation import ReconciliationService


def flange(wall, schedule, cls=600):
    return (
        f'BRIDA, INSERTO SOLDABLE (-SW), DE 2" DE DIAMETRO NOMINAL, {wall}" DE ESPESOR, CEDULA ({schedule}), '
        f"CLASE {cls}, CARA REALZADA (-RF), DE ACERO AL CARBONO, ESPECIFICACION ASTM A105/A105M, "
        "SIN RECUBRIMIENTO, DEBE CUMPLIR CON ASME B16.5."
    )


def flange_schedule_only(schedule):
    return (
        f'BRIDA, INSERTO SOLDABLE (-SW), DE 2" DE DIAMETRO NOMINAL, CEDULA {schedule}, CLASE 600, '
        "CARA REALZADA (-RF), DE ACERO AL CARBONO, ESPECIFICACION ASTM A105/A105M, ASME B16.5."
    )


def elbow(schedule):
    return (
        f'CODO 90 GRADOS, RADIO LARGO, SOLDABLE A TOPE (-BW), DE 4" DE DIAMETRO NOMINAL, CEDULA {schedule}, '
        "DE ACERO AL CARBONO, ESPECIFICACION ASTM A234 GR. WPB, ASME B16.9"
    )


def nipple(wall, schedule):
    return (
        f'NIPLE, DE 1" DE DIAMETRO NOMINAL, {wall}" DE ESPESOR, CEDULA ({schedule}), SIN COSTURA, '
        '6" DE LONGITUD, EXTREMOS PLANO X ROSCADO, DE ACERO AL CARBONO, ESPECIFICACION ASTM A106, GRADO B.'
    )


def reconcile(request, inventory_rows):
    state = HermesState()
    inv = pd.DataFrame(
        [{"stock": text, "code": code, "qty": 3} for code, text in inventory_rows]
    )
    req = pd.DataFrame([{"request": request, "qty": 2}])
    state.set_dataset(LoadedDataset(DataSource.INVENTORY, Path("i.xlsx"), inv))
    state.set_dataset(LoadedDataset(DataSource.REQUIREMENTS, Path("r.xlsx"), req))
    for key, name in {
        "inventory_description": "stock",
        "inventory_quantity": "qty",
        "inventory_code": "code",
        "requirements_description": "request",
        "requirements_quantity": "qty",
    }.items():
        state.set_mapping(key, name)
    return ReconciliationService().reconcile(state).matches.iloc[0]


LOWER = [
    (flange("0.344", "--, 160"), flange("0.218", "XS, 080")),  # R0082
    (flange("0.344", "160", 150), flange("0.218", "XS, 080", 150)),  # R3866
    (flange_schedule_only(160), flange_schedule_only(80)),
    (elbow(80), elbow(40)),
    (nipple("0.250", "160"), nipple("0.179", "XS, 080")),
]


@pytest.mark.parametrize("request_text,inventory_text", LOWER)
def test_lower_wall_is_never_assigned(request_text, inventory_text):
    row = reconcile(request_text, [("LOW", inventory_text)])
    assert row["cantidad_asignada"] == 0
    assert row["codigos_inventario"] == ""


GREATER = [
    (flange("0.218", "XS, 080"), flange("0.344", "160")),  # R3273, approved
    (flange_schedule_only(80), flange_schedule_only(160)),
    (elbow(40), elbow(80)),
    (nipple("0.179", "XS, 080"), nipple("0.250", "160")),
]


@pytest.mark.parametrize("request_text,inventory_text", GREATER)
def test_greater_wall_is_assigned_and_labelled(request_text, inventory_text):
    row = reconcile(request_text, [("HIGH", inventory_text)])
    assert row["cantidad_asignada"] == 2
    assert row["tipo_coincidencia"] == "ACEPTABLE_SUPERIOR"


def test_flange_with_equal_wall_is_assigned():
    row = reconcile(flange("0.344", "160"), [("SAME", flange("0.344", "--, 160"))])
    assert row["cantidad_asignada"] == 2
    assert row["tipo_coincidencia"] != "ACEPTABLE_SUPERIOR"


def test_flange_wall_must_be_verifiable_when_requested():
    no_wall = flange_schedule_only(160).replace("CEDULA 160, ", "")
    row = reconcile(flange("0.344", "160"), [("UNKNOWN", no_wall)])
    assert row["cantidad_asignada"] == 0


def test_equal_wall_is_consumed_before_greater_wall():
    row = reconcile(
        flange("0.218", "XS, 080"),
        [("HIGH", flange("0.344", "160")), ("SAME", flange("0.218", "XS, 080"))],
    )
    assert row["codigos_inventario"].split(",")[0].strip() == "SAME"
