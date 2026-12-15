"""Extract SAP dimensions by role, preserving measurements in source order."""

from __future__ import annotations

from dataclasses import dataclass
import re

from hermes.domain.materials import MaterialFamily as F
from hermes.services.material_parsing.catalog import POLICIES
from hermes.services.material_parsing.extractors.base import FamilyExtraction
from hermes.services.material_parsing.extractors.common import canonical_part, missing
from hermes.services.material_parsing.normalizer import NormalizedText
from hermes.services.material_parsing.thickness_resolver import ThicknessResolver
from hermes.services.material_parsing.universal import NUM_PATTERN, parse_inch_number

INCH = re.compile(
    rf'(?<![\d./])(?P<num>{NUM_PATTERN}|[.,]\d+|\d+,\d+)\s*(?:"+|PULG(?:ADAS?)?\b)'
    rf'(?:\s*\((?:(?P<repeat>{NUM_PATTERN})"|(?P<mm>[\d.,]+)\s*MM)\s*\))?'
)
SPEC = re.compile(
    r"\b(?:ASTM[ :\-]*)?(A|D)[ \-]*(36|105|106|182|193|194|216|234|283|307|312|"
    r"320|333|350|403|479|516|572|672|790|815|995|2240)(?=\b|M\b)|\bSAE J[ -]?429\b"
)
PRESSURE = re.compile(r"\b(?:CLAS[ES][ :]*(\d+)|(\d+)\s*(?:LIBRAS|LBS?\b|#))")
SCHEDULE = re.compile(
    r"\b(?:CED(?:ULA)?|SCHEDULE|SCH)[. :(-]*(?:(?:STD|XX?S)?\s*,\s*)?" r"(0*\d+S?|STD|XX?S)\b"
)
ENDS = re.compile(
    r"\b(ROSC(?:A ?D[OA]S?)?|THD?|NPT|BSPT?|SW|INSER ?TO SOLDABLE|"
    r"SOCKET WELD|CAJA (?:PARA )?SOLDAR|BW|BISELADOS?|BUTT WELD|PLANOS?|BRIDADOS?|RF|RTJ|OD)\b"
)
FITTINGS = {F.NIPPLES, F.TEES, F.REDUCERS, F.COUPLINGS, F.CAPS, F.OUTLETS}
STRUCTURAL = {F.PLATES, F.FLATS, F.PROFILES, F.ROUNDS, F.NEOPRENE, F.SHEETS}
TYPES = {
    F.CAPS: r"\b(MACHO|CAPA?|HEMBRA)\b",
    F.TEES: r"\b(RECTA|REDUCIDA|REDUCTORA|REDUCCION|ENVOLVENTE)\b",
    F.REDUCERS: r"\b(CONCENTRICA|EXCENTRICA|BUSHING)\b",
    F.COUPLINGS: r"\b(RECTO|REDUCIDO|REDUCCION|MEDIO)\b",
    F.OUTLETS: r"^(\w+)",
    F.VALVES: r"\b(COMPUERTA|GLOBO|RETENCION|CHECK|ESFERICA|BOLA|MARIPOSA|AGUJA|MACHO|SEGURIDAD|ALIVIO)\b",
    F.CLAMPS: r"\b(U|OMEGA|PERA|CREMALLERA)\b",
    F.PROFILES: r"\b(ANGULO|CANAL|IR|IPR|PTR|TUBULAR|LI)\b",
    F.ROUNDS: r"\b(SOLIDO|HUECO)\b",
    F.PLATES: r"(?:\b|PLACA)(LISA|ANTIDERRAPANTE|PERFORADA|ESTRIADA)\b",
    F.SHEETS: r"\b(LISA|ACANALADA)\b",
    F.NUTS: r"\b(UNION|HEXAGONAL|CUADRADA)\b",
    F.BOLTS: r"\b(HEXAGONAL|ALLEN|AVELLANADA|REDONDA)\b",
    F.WASHERS: r"\b(PLANAS?|PRESION)\b",
    F.CONNECTORS: r"\b(TEE|CODO|MACHO|HEMBRA|UNION|DERIVADOR)\b",
    F.GRATINGS: r"\b(DENTADA|ELECTROFORJADA|LISA)\b",
}
ALIASES = {
    "THREDOLET": "THREADOLET",
    "LI": "ANGULO",
    "CAP": "CAPA",
    "ESFERICA": "BOLA",
    "CHECK": "RETENCION",
    "REDUCIDA": "REDUCCION",
    "REDUCIDO": "REDUCCION",
    "REDUCTORA": "REDUCCION",
}


@dataclass(frozen=True)
class Measure:
    value: float
    match: re.Match
    role: str


class Fields:
    """Keep evidence, conflicts and required fields local to one description."""

    def __init__(self, family: F, source: NormalizedText):
        self.family = family
        self.source = source
        self.text = source.text
        self.values = {}
        self.evidence = []
        self.warnings = []
        policy = POLICIES[family]
        self.required = [policy.anchor, *policy.required]
        if policy.review:
            self.warnings.append("technical_review_required")

    def add(self, field, value, match):
        if field in self.values and self.values[field] != value:
            self.warnings.append(f"conflicting_{field}")
        else:
            self.values[field] = value
        self.evidence.append(self.source.evidence(field, *match.span()))

    def capture(self, field, pattern, *, first=False):
        for match in re.finditer(pattern, self.text):
            value = match[1] if match.groups() else match[0]
            self.add(field, ALIASES.get(value, value), match)
            if first:
                break

    def measure(self, field, dim):
        self.add(field, dim.value, dim.match)

    def result(self):
        required = tuple(dict.fromkeys(self.required))
        key = "|".join(
            [self.family.value, *(canonical_part(k, v) for k, v in sorted(self.values.items()))]
        )
        return FamilyExtraction(
            self.values,
            key,
            required,
            missing(required, self.values),
            tuple(self.warnings),
            tuple(self.evidence),
            "astm" in self.values,
            len(self.values) > len(required),
        )


def measurements(f: Fields) -> list[Measure]:
    dims = []
    for m in INCH.finditer(f.text):
        number = m["num"].replace(",", ".")
        value = parse_inch_number(number)
        if value <= 0 or re.fullmatch(r"\d{2,}/[24]", number):
            f.warnings.append("ambiguous_dimension")
        if m["repeat"] and abs(parse_inch_number(m["repeat"]) - value) > 0.0005:
            f.warnings.append("conflicting_dimension")
        if m["mm"] and abs(float(m["mm"].replace(",", ".")) - value * 25.4) > (
            0.5 if f.family in STRUCTURAL else 0.05
        ):
            f.warnings.append("conflicting_metric_dimension")
        suffix = f.text[m.end() :]
        label = re.match(
            r"\s*(?:D\s*E )?(ESP(?:ESOR|(?=\.))|LONG(?:\s*ITU[, ]*D|(?=\.))|ANCHO|ALTO|DIAMETRO|DIAM)\b",
            suffix,
        )
        role = label[1] if label else ""
        if role.startswith("LONG"):
            role = "LONGITUD"
        elif role.startswith("ESP"):
            role = "ESPESOR"
        if not role and re.search(r"ESPESOR(?: DE)?[ :]*$", f.text[: m.start()]):
            role = "ESPESOR"
        dims.append(Measure(value, m, role))
    return dims


def material(f: Fields):
    for m in SPEC.finditer(f.text):
        f.add("astm", m[1] + m[2] if m[1] else "SAE J429", m)
    f.capture("grado", r"\bGR(?:ADO)?[. :\-]+([A-Z0-9]+(?:-[A-Z0-9]+)?)\b")
    f.capture(
        "acabado", r"\b(SIN RECUBRIMIENTO|GALVANIZADO|CADMINIZADO|ZINCADO|PINTADO|TEFLONADO)\b"
    )
    if f.values.get("astm") in {
        "A106",
        "A182",
        "A234",
        "A283",
        "A312",
        "A403",
        "A572",
        "A516",
        "A350",
        "A333",
    }:
        f.required.append("grado")
    if re.search(r"\b(?:INOXIDABLE|NEOPRENO|ALUMINIO|COBRE|PVC|BRONCE)\b", f.text):
        f.capture("material", r"\b(INOXIDABLE|NEOPRENO|ALUMINIO|COBRE|PVC|BRONCE)\b")
        if f.family != F.VALVES and f.values.get("astm") in {"A105", "A106", "A36", "A234"}:
            f.warnings.append("conflicting_material")
    if f.family in FITTINGS | STRUCTURAL and re.search(
        r"\b(?:ACERO AL CARBON\w*|A\.C\.)", f.text
    ):
        if f.values.get("astm") in {"A182", "A312", "A403"}:
            f.warnings.append("conflicting_material")
    if f.family in STRUCTURAL and f.values.get("astm") not in {
        None,
        "A36",
        "A283",
        "A516",
        "A572",
    }:
        f.warnings.append("technical_review_required")
    if f.family in FITTINGS and f.values.get("astm") not in {
        None,
        "A105",
        "A106",
        "A182",
        "A234",
        "A312",
        "A333",
        "A350",
        "A403",
    }:
        f.warnings.append("technical_review_required")
    if "CON RECUBRIMIENTO" in f.text and not f.values.get("acabado"):
        f.warnings.append("unknown_coating")
    if re.search(
        r"\b(?:O BIEN|ALTERNATIVA|NO INCLUYE|EXCEPTO|KIT|JUEGO|SEGUN PLANO)\b", f.text
    ):
        f.warnings.append("ambiguous_item")


def connection(f: Fields):
    for m in PRESSURE.finditer(f.text):
        if int(m[1] or m[2]) not in {
            150,
            300,
            400,
            600,
            800,
            900,
            1500,
            2500,
            3000,
            6000,
            9000,
        }:
            f.warnings.append("unknown_pressure")
        f.add("clase", int(m[1] or m[2]), m)
    f.capture("fabricacion", r"\b(SIN COSTURA|CON COSTURA|SMLS|ERW)\b")
    if f.values.get("fabricacion") == "SMLS":
        f.values["fabricacion"] = "SIN COSTURA"
    ends = []
    for m in ENDS.finditer(f.text):
        token = m[0]
        for prefix, name in (
            ("ROSC", "TH"),
            ("TH", "TH"),
            ("INSER", "SW"),
            ("SOCKET", "SW"),
            ("CAJA", "SW"),
            ("BISEL", "BW"),
            ("BUTT", "BW"),
            ("PLANO", "PL"),
            ("BRIDAD", "FL"),
        ):
            if token.startswith(prefix):
                token = name
                break
        if token in {"NPT", "BSP", "BSPT"}:
            f.add("rosca", token, m)
            token = "TH"
        if not ends or token != ends[-1]:
            ends.append(token)
        f.evidence.append(f.source.evidence("extremos", *m.span()))
    if ends:
        f.values["extremos"] = "/".join(ends)
    if len(ends) > 1 and not re.search(r"\bX\b", f.text) and f.family in FITTINGS:
        f.warnings.append("ambiguous_ends")


def pipe_dimensions(f: Fields, dims: list[Measure], walls: list[Measure]):
    family = f.family
    kind = f.values.get("tipo")
    if family == F.OUTLETS:
        start = re.search(r"\b(?:RANGO|CABEZAL)(?: DE)?[ :]*", f.text)
        group = []
        if start:
            for d in dims:
                if d.match.start() >= start.end():
                    if group and f.text[
                        group[-1].match.end() : d.match.start()
                    ].strip() not in {"-", "A"}:
                        break
                    group.append(d)
        elif len(dims) >= 2 and re.search(r'"\s*X\s*\d', f.text):
            group = dims[:-1]
        if group:
            f.values["rango"] = tuple(sorted(d.value for d in group))
            f.evidence.append(
                f.source.evidence("rango", group[0].match.start(), group[-1].match.end())
            )
            dims = [d for d in dims if d not in group]
            if len(group) > 2:
                f.warnings.append("ambiguous_range")
        if kind not in {"SOCKOLET", "THREADOLET", "WELDOLET"}:
            f.warnings.append("technical_review_required")

    if family == F.NIPPLES:
        lengths = [d for d in dims if d.role == "LONGITUD"]
        if (
            not lengths
            and len(dims) == 2
            and re.fullmatch(r"\s*X\s*", f.text[dims[0].match.end() : dims[1].match.start()])
            and not dims[1].role
        ):
            lengths = dims[1:]
        for d in lengths:
            f.measure("longitud", d)
        dims = [d for d in dims if d not in lengths]

    if dims:
        f.measure("diametro", dims[0])
        if dims[0].role in {"ANCHO", "ALTO", "LONGITUD"}:
            f.warnings.append("ambiguous_dimension")
    reducing = family == F.REDUCERS or kind == "REDUCCION"
    if reducing:
        f.required.append("derivacion")
        if len(dims) >= 2:
            f.measure("derivacion", dims[1])
            if dims[1].value >= dims[0].value:
                f.warnings.append("ambiguous_reduction")
    if len(dims) > (2 if reducing else 1):
        f.warnings.append("multiple_diameter_candidates")
    if kind == "ENVOLVENTE":
        f.warnings.append("technical_review_required")
    if family == F.REDUCERS:
        f.capture("construccion", r"\bSWAGE\b")
    if family == F.CAPS and kind == "MACHO":
        f.capture("cabeza", r"\b(HEXAGONAL|CUADRADA|REDONDA)\b")
        f.required.append("cabeza")
    if family == F.VALVES:
        f.capture("trim", r"\bTRIM[ :]+([A-Z0-9]+)")
        f.capture("paso", r"\bPASO (COMPLETO|REDUCIDO)\b")
        f.capture("operador", r"\b(VOLANTE|PALANCA|NEUMATICO|ELECTRICO|ENGRANES)\b")
        return
    if family == F.NIPPLES and "clase" in f.values:
        f.warnings.append("technical_review_required")
    if (
        family == F.NIPPLES
        or kind == "WELDOLET"
        or f.values.get("extremos") == "BW"
        or "SWAGE" in f.text
    ):
        f.required.append("pared")
    elif kind != "MACHO":
        f.required.append("clase")
    schedules = list(SCHEDULE.finditer(f.text))
    if len(schedules) > (2 if reducing else 1) or len(walls) > (2 if reducing else 1):
        f.warnings.append("conflicting_wall_data")
    if reducing and (schedules or walls or "pared" in f.required):
        f.required.extend(["pared", "pared_derivacion"])
        if len(walls) == 1:
            f.warnings.append("unresolved_branch_wall")
        if len(dims) == 2:
            for measurements in (schedules, [w.match for w in walls]):
                if len(measurements) == 2 and not (
                    measurements[0].start() < dims[1].match.start() < measurements[1].start()
                ):
                    f.warnings.append("ambiguous_wall_order")
    for index, field in enumerate(("pared", "pared_derivacion") if reducing else ("pared",)):
        diameter = f.values.get("derivacion" if index else "diametro")
        if not diameter:
            continue
        schedule = schedules[min(index, len(schedules) - 1)] if schedules else None
        token = schedule[1].lstrip("0") if schedule else ""
        explicit = walls[index] if index < len(walls) else None
        if not schedule and not explicit:
            continue
        wall = ThicknessResolver().resolve(
            diameter,
            int(token) if token.isdigit() else None,
            token if not token.isdigit() else None,
            explicit.value if explicit else None,
        )
        f.warnings.extend(wall.warnings)
        if wall.espesor_pared_in:
            f.add(field, wall.espesor_pared_in, explicit.match if explicit else schedule)
        if schedule and explicit:
            f.evidence.append(f.source.evidence(field, *schedule.span()))


def structure(f: Fields, dims: list[Measure]):
    if f.family == F.ROUNDS:
        for d in dims:
            f.measure("diametro", d)
    elif f.family == F.PROFILES:
        if f.values.get("tipo") != "ANGULO":
            f.warnings.append("technical_review_required")
            f.capture("peso_lb_ft", r"([\d.]+)\s*LB/FT")
        if len(dims) == 1 and "LADOS IGUALES" in f.text:
            f.measure("alto", dims[0])
            f.measure("ancho", dims[0])
        else:
            for key, d in zip(("alto", "ancho", "espesor"), dims):
                f.measure(key, d)
            if len(dims) > 3:
                f.warnings.append("ambiguous_dimension")
    elif f.family == F.FLATS:
        if len(dims) == 2 and "espesor" not in f.values:
            f.measure("espesor", dims.pop())
        for d in dims:
            f.measure("ancho", d)
    else:
        if re.search(r"\b(?:ANCHO|ALTO|DIMENSIONES)\b|\d\s*X\s*\d", f.text):
            f.warnings.append("cut_dimensions_require_review")
        f.capture("dureza", r"(\d+) SHORE")
        if dims:
            f.values["dimensiones"] = tuple(d.value for d in dims)
            f.warnings.append("cut_dimensions_require_review")
        if f.family == F.PLATES and f.values.get("tipo") != "LISA":
            f.warnings.append("technical_review_required")
    if re.search(r"\b(?:LARGO|LARGA|LONGITUD|CORTE|CORTADA|MM X|MTS? X)\b", f.text):
        f.warnings.append("cut_dimensions_require_review")


def hardware(f: Fields, dims: list[Measure]):
    if dims:
        f.measure("diametro", dims[0])
    if f.family == F.BOLTS:
        f.capture("tuercas", r"\b0*(\d+) TUERCAS?\b")
        f.capture("arandelas", r"\b0*(\d+) ARANDELAS?\b")
        if "TUERCA" in f.text or "ARANDELA" in f.text:
            f.warnings.append("technical_review_required")
        f.capture("cuerda", r"\b(PARCIAL|CORRIDA|COMPLETA)\b")
        f.capture("pieza", r"^(PERNO|TORNILLO)")
        if len(dims) > 1:
            f.measure("longitud", dims[1])
        if len(dims) > 2 or "INCLUYE" in f.text:
            f.warnings.append("ambiguous_dimension")
    elif f.family == F.NUTS:
        if f.values.get("tipo") == "UNION":
            connection(f)
            f.required.extend(["extremos", "clase"])
        else:
            f.required.extend(["rosca", "grado", "acabado"])
        if len(dims) > 1:
            f.warnings.append("multiple_diameter_candidates")
    elif f.family == F.CLAMPS:
        if len(dims) > 1:
            f.measure("varilla", dims[1])
        f.capture("tuercas", r"\b0*(\d+) TUERCAS?\b")
        f.capture("forro", r"\bPVC\b")
    elif f.family == F.CONNECTORS:
        connection(f)
        if len(dims) > 1:
            f.measure("derivacion", dims[1])
        if len(dims) >= 3:
            f.measure("tercera_salida", dims[2])
    elif f.family == F.BUSHINGS:
        f.capture("longitud", r"(\d+) (?:MM|MILIMETROS) DE LONGITUD")
    f.capture("rosca", r"\b(UNC|UNF|NC|NF|UN)\b")
    f.capture("paso", r"(\d+)\s*(?:HILOS|TPI|UNC|UNF)\b")


class CatalogExtractor:
    def __init__(self, family: F):
        self.family = family

    def extract(self, normalized: NormalizedText) -> FamilyExtraction:
        f = Fields(self.family, normalized)
        if self.family == F.ASSEMBLIES:
            f.capture("tipo", r"^(\w+)")
            f.capture("plano", r"\bPLANO[ :]+([A-Z0-9]+(?: *- *[A-Z0-9]+)*)")
            f.capture("udc", r"\bUDC[ :]+([A-Z0-9]+(?: *- *[A-Z0-9]+)*)")
            f.capture("posicion", r"\b(?:NUMERO|NO\.?)[ :]+(\w+)")
            for key in ("plano", "udc"):
                if key in f.values:
                    f.values[key] = f.values[key].replace(" ", "")
            return f.result()
        if self.family in TYPES:
            f.capture("tipo", TYPES[self.family], first=self.family in {F.NUTS, F.VALVES})
        material(f)
        dims = []
        walls = []
        for d in measurements(f):
            if d.role == "ESPESOR":
                if self.family in FITTINGS:
                    walls.append(d)
                else:
                    f.measure("espesor", d)
            else:
                dims.append(d)
        if self.family in FITTINGS or self.family == F.VALVES:
            connection(f)
            pipe_dimensions(f, dims, walls)
        elif self.family in STRUCTURAL:
            structure(f, dims)
        elif self.family == F.NOZZLES:
            if dims:
                f.measure("diametro", dims[0])
            f.capture("parte", r"NUMERO DE PARTE[ :]+([\w/]+(?: *- *\w+)*)")
            if "parte" in f.values:
                f.values["parte"] = f.values["parte"].replace(" ", "")
        elif self.family == F.INSTRUMENTS:
            f.capture("tipo", r"^(\w+)")
            f.capture("modelo", r"\bMODELO[ :]+([\w/-]+)")
        elif self.family == F.TAPES:
            if dims:
                f.measure("ancho", dims[0])
            f.capture("tipo", r"\b(PTFE|PLASTICO|AISLANTE|TEFLON)\b", first=True)
            f.capture("longitud", r"([\d.]+) METROS DE LONGITUD")
        elif self.family == F.INSULATION_KITS:
            connection(f)
            if dims:
                f.measure("diametro", dims[0])
            f.capture("cara", r"\b(REALZADA|PLANA|RTJ)\b")
        elif self.family == F.SEALING_SHEETS:
            f.capture("tipo", r"^(GARLOCK|ASBESTO)")
        elif self.family == F.PUTTIES:
            f.capture("resina", r"\b(NOVOLAC|POLIESTER|POLIURETANO)\b")
            f.capture("relleno", r"\b(ACERO DE ALTO SILICIO|CERAMICA|ALUMINIO)\b")
        elif self.family == F.CABLES:
            f.capture("calibre", r"([\d/]+)\s*AWG")
        elif self.family in {F.GRATINGS, F.STRAPS, F.BUCKLES}:
            if dims:
                f.values["dimensiones"] = tuple(d.value for d in dims)
                for d in dims:
                    f.evidence.append(normalized.evidence("dimensiones", *d.match.span()))
        else:
            hardware(f, dims)
        return f.result()
