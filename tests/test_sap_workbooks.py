"""Regression pairs from the local June snapshot. No production writes."""

from pathlib import Path

import pandas as pd
import pytest

from hermes.domain.models import DataSource, HermesState, LoadedDataset
from hermes.services.reconciliation import ReconciliationService

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"
INV = FIXTURES / "INVENTARIOS GENERALES 15.06.2026.xlsx"
REQ = FIXTURES / "CONTROL MATERIALES 16.06.2026.xlsx"


@pytest.fixture(scope="module")
def workbooks():
    if not INV.is_file() or not REQ.is_file():
        pytest.skip("Falta el corte local SAP de junio de 2026")
    return (
        pd.read_excel(INV, usecols=["CODIGO", "Descripcion Larga", "U.M."]),
        pd.read_excel(REQ, usecols=["DESCRIPCION DEL MATERIAL", "UNIDAD"]),
    )


# Excel line numbers, inventory code and expected decision. Each pair starts
# with one stock unit to isolate the decision from prior stock consumption.
@pytest.mark.parametrize(
    "request_row,stock_row,code,decision",
    [
        (12, 4324, 30113525, "CUBIERTO"),
        (118, 4397, 30128456, "SIN_COINCIDENCIA"),
        (19, 3870, 30137111, "CUBIERTO"),
        (22, 4527, 30109331, "CUBIERTO"),
        (31, 6284, 30131726, "CUBIERTO"),
        (53, 4373, 30140688, "CUBIERTO"),
        (86, 5178, 30114472, "CUBIERTO"),
        (99, 157, 30161854, "CUBIERTO"),
        (100, 7225, 15708729, "CUBIERTO"),
        (176, 6333, 30000959, "CUBIERTO"),
        (277, 7217, 10469110, "CUBIERTO"),
        (467, 4890, 30136907, "CUBIERTO"),
        (977, 7214, 10306182, "CUBIERTO"),
        (1880, 1671, 30189975, "CUBIERTO"),
        (2341, 6640, 30139166, "CUBIERTO"),
        (14, 6696, 30176685, "REVISION_REQUERIDA"),
        (167, 4949, 30134747, "SIN_COINCIDENCIA"),
        (355, 85, 30154026, "REVISION_REQUERIDA"),
        (3323, 498, 30126835, "REVISION_REQUERIDA"),
        (3362, 1665, 30114959, "REVISION_REQUERIDA"),
        (1090, 4992, 30169695, "REVISION_REQUERIDA"),
        (262, 7164, 10482742, "REVISION_REQUERIDA"),
        (560, 1291, 30109848, "SIN_COINCIDENCIA"),
        (1778, 3927, 30117105, "SIN_COINCIDENCIA"),
        (211, 896, 30184447, "SIN_COINCIDENCIA"),
        (15, 3328, 30191743, "SIN_COINCIDENCIA"),
        (257, 94, 30149259, "SIN_COINCIDENCIA"),
        (53, 4368, 30113561, "SIN_COINCIDENCIA"),
    ],
)
def test_real_sap_pair(workbooks, request_row, stock_row, code, decision):
    inv, req = workbooks
    assert inv.iloc[stock_row - 2]["CODIGO"] == code
    state = HermesState()
    for source, path, frame, line in (
        (DataSource.INVENTORY, INV, inv, stock_row),
        (DataSource.REQUIREMENTS, REQ, req, request_row),
    ):
        selected = frame.iloc[[line - 2]].reset_index(drop=True).assign(qty=1)
        state.set_dataset(LoadedDataset(source, path, selected))
    for key, name in {
        "inventory_description": "Descripcion Larga",
        "inventory_quantity": "qty",
        "inventory_code": "CODIGO",
        "requirements_description": "DESCRIPCION DEL MATERIAL",
        "requirements_quantity": "qty",
    }.items():
        state.set_mapping(key, name)
    report = ReconciliationService().reconcile(state)
    row = report.matches.iloc[0]
    assert row.estado == decision, row.motivo_decision
    assert row.cantidad_asignada == int(decision == "CUBIERTO")
    assert report.inventory.iloc[0].cantidad_restante == 1 - row.cantidad_asignada
    if decision != "SIN_COINCIDENCIA":
        assert row.codigos_inventario == str(code)
