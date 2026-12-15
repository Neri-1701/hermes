"""Safety properties for production parsing, search and sequential allocation."""

from pathlib import Path

import pandas as pd
import pytest

from hermes.domain.materials import MaterialFamily as F
from hermes.domain.models import DataSource, HermesState, LoadedDataset
from hermes.services import MaterialParser
from hermes.services.column_mapping import ColumnMappingPreferences
from hermes.services.material_parsing.extractors import EXTRACTORS
from hermes.services.reconciliation import ReconciliationService
from hermes.config import MAPPING_FIELDS

NIPPLE = (
    'NIPLE, DE 1" (25.40MM) DE DIAMETRO NOMINAL, 0.250" (06.350MM) DE ESPESOR, '
    'CEDULA (---, 160), SIN COSTURA, 6" (152.40MM) DE LONGITUD, EXTREMOS PLANO X ROSCADO, '
    "DE ACERO AL CARBONO, SIN RECUBRIMIENTO, ESPECIFICACION ASTM A106, GRADO B, ASME B16.11."
)
SAP_NIPPLE = (
    'NIPLE, DE ACERO AL CARBONO, SIN RECUBRIMIENTO, DE 1.00" DE DIAMETRO NOMINAL, '
    '0.250" DE ESPESOR, CEDULA: (160) (---), X 6.00" DE LONGITUD, SIN COSTURA, EXTREMOS: '
    "PLANO X ROSCADO (TOE), ESPECIFICACION: ASTM: A106, GRADO: B, ASME: B1.20.1, ASME: B16.11/ASME: B36.10."
)
PLATE = 'PLACA LISA, DE 1/2" (12.700MM) DE ESPESOR, DE ACERO AL CARBONO, SIN RECUBRIMIENTO, ESPECIFICACION ASTM A36.'
REDUCER = 'REDUCCIÓN CONCÉNTRICA DE 4" A 3" DIÁMETRO EXTREMOS BISELADOS ASTM-A-234 GRADO WPB CÉDULA 80'
VALVE = 'VÁLVULA DE COMPUERTA DE 3/4" EXTREMOS ROSCADOS, CLASE 800, ASTM A105, TRIM 8'
SOCKET = 'SOCKOLET DE 3/4" RANGO 10.0"-3.00", 3000 LIBRAS, ASTM A105'


def state_for(request, inventory, req_unit="PZA", inv_unit="PZA"):
    state = HermesState()
    for source, row in (
        (
            DataSource.INVENTORY,
            {"stock": inventory, "code": 30140688, "qty": 3, "U.M.": inv_unit},
        ),
        (DataSource.REQUIREMENTS, {"request": request, "qty": 2, "UNIDAD": req_unit}),
    ):
        state.set_dataset(LoadedDataset(source, Path("test.xlsx"), pd.DataFrame([row])))
    for key, name in {
        "inventory_description": "stock",
        "inventory_quantity": "qty",
        "inventory_code": "code",
        "requirements_description": "request",
        "requirements_quantity": "qty",
    }.items():
        state.set_mapping(key, name)
    return state


def compare(*args):
    return ReconciliationService().reconcile(state_for(*args)).matches.iloc[0]


def test_catalog_is_wired_and_maps_real_sap_headers(tmp_path):
    assert set(EXTRACTORS) == set(F) - {F.UNKNOWN}
    fields = {field.key: field for field in MAPPING_FIELDS}
    prefs = ColumnMappingPreferences(tmp_path / "prefs.json")
    columns = (
        "DESCRIPCION LARGA2",
        "DESCRIPCION DEL MATERIAL",
        "CANTIDAD INICIAL",
        "CANTIDAD TOTAL",
    )
    assert prefs.suggest(fields["requirements_description"], columns) == columns[1]
    assert prefs.suggest(fields["requirements_quantity"], columns) == columns[3]
    assert prefs.suggest(fields["inventory_quantity"], ("CANT", "Almacén")) == "CANT"


def test_nipple_real_pair_search_and_allocation():
    state = state_for(NIPPLE, SAP_NIPPLE)
    service = ReconciliationService()
    result = service.search_inventory(state, NIPPLE.lower()).iloc[0]
    assert result.codigo == "30140688"
    assert result.tipo_coincidencia == "EXACTA"
    report = service.reconcile(state)
    assert report.inventory.iloc[0].cantidad_restante == 1
    assert report.matches.iloc[0].cantidad_asignada == 2
    assert service.search_inventory(state, NIPPLE).iloc[0].cantidad_disponible == 3


@pytest.mark.parametrize(
    "old,new",
    [
        ('6.00"', '5.00"'),
        ("160", "80"),
        ("PLANO X ROSCADO", "ROSCADOS"),
        ("SIN COSTURA", "CON COSTURA"),
        ("A106", "A105"),
        ("GRADO: B", "GRADO: C"),
        ("SIN COSTURA", ""),
        ("SIN RECUBRIMIENTO", "GALVANIZADO"),
        ("GRADO: B", ""),
        ("SIN COSTURA", "SIN COSTURA, SCH 40"),
        ("SIN COSTURA", 'SIN COSTURA, 3"'),
        ("SIN COSTURA", "SIN COSTURA, CON COSTURA"),
        ('6.00"', '6.00" (80MM)'),
    ],
)
def test_change_one_attribute_never_consumes_stock(old, new):
    other = SAP_NIPPLE.replace(old, new)
    assert other != SAP_NIPPLE
    assert compare(NIPPLE, other).cantidad_asignada == 0
    assert compare(other, NIPPLE).cantidad_asignada == 0


def test_missing_and_conflict_are_different():
    missing = compare(NIPPLE, SAP_NIPPLE.replace("SIN COSTURA", ""))
    assert missing.estado == "REVISION_REQUERIDA"
    assert "fabricacion" in missing.motivo_decision
    assert missing.score_coincidencia < 1
    assert (
        compare(NIPPLE, SAP_NIPPLE.replace("SIN COSTURA", "").replace("A106", "A105")).estado
        == "SIN_COINCIDENCIA"
    )


def test_reducer_resolves_two_walls_separately():
    parsed = MaterialParser().parse_description(REDUCER)
    assert parsed.attributes["pared"] == 0.337
    assert parsed.attributes["pared_derivacion"] == 0.300
    assert compare(REDUCER, REDUCER.lower()).estado == "CUBIERTO"
    for variation in ('3" A 4"', '4" A 2"', '4" A 3" A 2"'):
        assert compare(REDUCER, REDUCER.replace('4" A 3"', variation)).cantidad_asignada == 0
    assert compare(REDUCER, REDUCER.replace("CONCÉNTRICA", "EXCENTRICA")).cantidad_asignada == 0
    explicit = REDUCER.replace('4" A 3"', '4" 0.337" DE ESPESOR A 3" 0.280" DE ESPESOR')
    assert compare(explicit, explicit).cantidad_asignada == 0


def test_plate_by_area_and_cut_or_unit_mismatch():
    assert compare(PLATE, PLATE, "M²", "M2.").estado == "CUBIERTO"
    for unit in ("KG", "PZA", "M", "", None):
        assert compare(PLATE, PLATE, "M2", unit).cantidad_asignada == 0
    for extra in (" CORTE", ' X 48" X 96"', " DE 3 X 2 M", " DE 1 M DE ANCHO"):
        assert compare(PLATE + extra, PLATE, "M2", "M2").cantidad_asignada == 0


def test_outlet_range_is_not_branch_diameter():
    other = 'SOCKOLET RANGO: 3" - 10", DE 0.75" DE DIAMETRO NOMINAL CLASE: 3000 ASTM: A105'
    assert compare(SOCKET, other).estado == "CUBIERTO"
    for old, new in [
        ("SOCKOLET", "THREDOLET"),
        ("3000", "6000"),
        ('10"', '12"'),
        ("0.75", "1.00"),
    ]:
        assert compare(SOCKET, other.replace(old, new)).estado == "SIN_COINCIDENCIA"


def test_evidence_points_back_to_original_text():
    raw = "  reducción, de 1 – 1/2” a 3/4” concéntrica, extremos biselados, ASTM A234, GRADO WPB SCH 80"
    parsed = MaterialParser().parse_description(raw)
    assert parsed.attributes["diametro"] == 1.5
    assert parsed.attributes["derivacion"] == 0.75
    assert all(raw[e.start : e.end] == e.text for e in parsed.evidence_spans)
    assert any(e.field == "diametro" and e.text == "1 – 1/2”" for e in parsed.evidence_spans)


@pytest.mark.parametrize(
    "text",
    [
        VALVE,
        'ABRAZADERA TIPO U DE 3" VARILLA 3/8" GALVANIZADO ASTM A307',
        "SPOOL NUMERO 2, PREFABRICADO DE BRIDA, UDC: D-1 PLANO: A-123",
        'COPLE RECTO 1" ROSCADO CLASE 3000 CLASE 6000 ASTM A105',
        'COPLE RECTO 11/2" ROSCADO CLASE 3000 ASTM A105',
        'TEE RECTA DE 2" EXTREMOS BISELADOS ASTM A234 GRADO WPB',
    ],
)
def test_even_identical_descriptions_may_need_review(text):
    row = compare(text, text)
    assert row.estado == "REVISION_REQUERIDA"
    assert row.cantidad_asignada == 0


def test_conflicting_valve_trim_not_suggested():
    assert compare(VALVE, VALVE.replace("TRIM 8", "TRIM 16")).estado == "SIN_COINCIDENCIA"


def test_stud_decimal_repeat_is_not_length():
    left = 'ESPÁRRAGO DE 1-1/8" (1.125") DE DIÁMETRO, X 7-3/4" (7.750")DE LONGITUD, ASTM: A193, GRADO: B7M'
    right = 'ESPARRAGO DE 1 - 1/8" (1.125") DE DIAMETRO, X 7 - 1/2" (7.500" ) DE LONGITUD, ASTM: A193, GRADO: B7M'
    assert MaterialParser().parse_description(left).attributes["longitud"] == 7.75
    assert MaterialParser().parse_description(right).attributes["longitud"] == 7.5
    assert compare(left, right).estado == "SIN_COINCIDENCIA"


def test_prefabricated_plate_is_not_a_blind_flange():
    flange = 'BRIDA CIEGA DE 3" CLASE 600 CARA REALZADA ACERO AL CARBONO ASTM A105'
    assembly = (
        'BRIDA CIEGA PREFABRICADA 3" CLASE 600 PREFABRICADO DE 1 PIEZA DE PLACA ASTM A36.'
    )
    assert compare(flange, assembly).estado == "SIN_COINCIDENCIA"


@pytest.mark.parametrize("text,quantity", [(VALVE, 3), (NIPPLE, 0)])
def test_user_report_does_not_label_suggestions_as_allocated(text, quantity):
    state = state_for(text, text)
    state.dataset_for(DataSource.INVENTORY).dataframe.loc[0, "qty"] = quantity
    report = ReconciliationService().reconcile(state)
    assert report.matches.iloc[0].codigos_inventario == "30140688"
    assert report.user_report.iloc[0]["codigo(s) asignado(s)"] == ""
    assert report.user_report.iloc[0]["descripcion(es) asignada(s)"] == ""


def test_unrecognized_explicit_grade_is_not_an_omitted_grade():
    text = 'ESPARRAGO DE 1-1/2" X 9-1/2" DE LONGITUD ASTM A193 GRADO 87M'
    assert compare(text, text.replace("87M", "B7M")).cantidad_asignada == 0


def test_required_sour_service_is_directional():
    service = NIPPLE + " ANSI/NACE MR0175/ISO 15156-2"
    assert compare(service, SAP_NIPPLE).estado == "REVISION_REQUERIDA"
    assert compare(service, SAP_NIPPLE + " NACE MR0103").estado == "SIN_COINCIDENCIA"
    assert compare(service, SAP_NIPPLE + " NACE MR-0175").estado == "CUBIERTO"
    assert compare(NIPPLE, SAP_NIPPLE + " NACE MR-0175").estado == "CUBIERTO"
