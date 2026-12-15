"""SAP family policies shared by localization, extraction and reconciliation."""

from dataclasses import dataclass
import re

from hermes.domain.materials import MaterialFamily as F


@dataclass(frozen=True)
class Policy:
    prefix: str
    anchor: str
    required: tuple[str, ...]
    unit: str
    review: bool = False


# The anchor is necessary even to suggest a candidate. Additional requirements
# depend on geometry (e.g. reducing tee) and are added by the extractor.
POLICIES = {
    F.ASSEMBLIES: Policy(
        "DETALLE|SPOOL|SOPORTE|ARREGLO|COMAL|CARRETE|PIEZA|ELEMENTO|RODAPIE|BARANDALES?|ESCALON|PREFABRICAD[OA]",
        "plano",
        ("tipo", "posicion", "udc"),
        "PZA",
        True,
    ),
    F.NOZZLES: Policy("BOQUILLA", "diametro", ("parte", "material"), "PZA", True),
    F.INSTRUMENTS: Policy("DETECTOR|INDICADOR", "modelo", ("tipo",), "PZA", True),
    F.TAPES: Policy("CINTA|CINCHO", "ancho", ("tipo", "longitud"), "PZA", True),
    F.INSULATION_KITS: Policy("KIT DE AISLAMIENTO", "diametro", ("clase", "cara"), "JGO", True),
    F.SEALING_SHEETS: Policy("GARLOCK|ASBESTO", "espesor", ("tipo",), "M2", True),
    F.NIPPLES: Policy(
        "NIPLE", "diametro", ("longitud", "pared", "extremos", "fabricacion", "astm"), "PZA"
    ),
    F.CAPS: Policy("TAPON", "diametro", ("tipo", "extremos", "astm"), "PZA"),
    F.TEES: Policy("TEE|TE", "diametro", ("tipo", "extremos", "astm"), "PZA"),
    F.REDUCERS: Policy(
        "REDUCCION", "diametro", ("derivacion", "tipo", "extremos", "astm"), "PZA"
    ),
    F.COUPLINGS: Policy(
        "COPLE|MEDIO COPLE", "diametro", ("tipo", "extremos", "clase", "astm"), "PZA"
    ),
    F.OUTLETS: Policy(
        "SOCKOLET|THREA?DOLET|WELDOLET|ELBOLET|LATROLET|NIPOLET",
        "diametro",
        ("tipo", "rango", "astm"),
        "PZA",
    ),
    F.PLATES: Policy("PLACA|PLACALISA", "espesor", ("tipo", "astm"), "M2"),
    F.FLATS: Policy("SOLERA", "espesor", ("ancho", "astm"), "M"),
    F.ROUNDS: Policy("REDONDO", "diametro", ("tipo", "astm"), "M"),
    F.PROFILES: Policy(
        "PERFIL|ANGULO|VIGA|CANAL", "alto", ("tipo", "ancho", "espesor", "astm"), "M"
    ),
    F.BOLTS: Policy(
        "TORNILLO|PERNO",
        "diametro",
        ("tipo", "longitud", "rosca", "cuerda", "grado", "acabado", "astm"),
        "PZA",
    ),
    F.NUTS: Policy("TUERCA", "diametro", ("tipo", "astm"), "PZA"),
    F.CLAMPS: Policy(
        "ABRAZADERA", "diametro", ("tipo", "varilla", "astm", "acabado"), "PZA", True
    ),
    F.VALVES: Policy("VALVULA", "diametro", ("tipo", "extremos", "clase", "astm"), "PZA", True),
    F.CONNECTORS: Policy(
        "CONECTOR", "diametro", ("tipo", "derivacion", "extremos", "grado"), "PZA", True
    ),
    F.GRATINGS: Policy("REJILLA", "dimensiones", ("tipo", "acabado"), "M2", True),
    F.PUTTIES: Policy("MASILLA", "resina", ("relleno",), "KG", True),
    F.TUBING: Policy("TUBING", "diametro", ("espesor", "grado"), "M", True),
    F.SHEETS: Policy("LAMINA", "espesor", ("tipo", "astm"), "M2", True),
    F.STRAPS: Policy("FLEJE", "dimensiones", ("grado",), "M", True),
    F.BUCKLES: Policy("HEBILLA", "dimensiones", ("grado",), "PZA", True),
    F.WASHERS: Policy("ARANDELAS?", "diametro", ("tipo", "astm"), "PZA", True),
    F.BUSHINGS: Policy("MEDIA CANA", "diametro", ("espesor", "longitud"), "PZA", True),
    F.NEOPRENE: Policy("NEOPRENO", "espesor", ("dureza",), "M2", True),
    F.CABLES: Policy("CABLE", "calibre", ("material",), "M", True),
}

PREFIX = re.compile(
    "^(?:"
    + "|".join(f"(?P<{family.name}>{p.prefix})" for family, p in POLICIES.items())
    + r")\b"
)
