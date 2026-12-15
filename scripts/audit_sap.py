"""Replay the local CONTROL and INVENTARIOS workbooks through the production service."""

from argparse import ArgumentParser
from pathlib import Path
import math
import pandas as pd

from hermes.domain.models import DataSource, HermesState, LoadedDataset
from hermes.services.reconciliation import ReconciliationService


def load_state(inventory: Path, requirements: Path) -> HermesState:
    state = HermesState()
    for source, path, columns in (
        (DataSource.INVENTORY, inventory, ["CODIGO", "Descripcion Larga", "CANT", "U.M."]),
        (
            DataSource.REQUIREMENTS,
            requirements,
            ["DESCRIPCION DEL MATERIAL", "CANTIDAD TOTAL", "UNIDAD"],
        ),
    ):
        frame = pd.read_excel(path, usecols=columns)
        state.set_dataset(LoadedDataset(source, path, frame))
    for key, name in {
        "inventory_description": "Descripcion Larga",
        "inventory_quantity": "CANT",
        "inventory_code": "CODIGO",
        "requirements_description": "DESCRIPCION DEL MATERIAL",
        "requirements_quantity": "CANTIDAD TOTAL",
    }.items():
        state.set_mapping(key, name)
    return state


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("inventory", type=Path)
    cli.add_argument("requirements", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    state = load_state(args.inventory, args.requirements)
    report = ReconciliationService().reconcile(state)
    matches, stock = report.matches, report.inventory
    if (stock.cantidad_restante < 0).any() or not math.isclose(
        stock.cantidad_asignada.sum(), matches.cantidad_asignada.sum()
    ):
        raise ValueError("Saldo de inventario inconsistente")
    if (matches.cantidad_asignada > matches.cantidad_requerida).any() or (
        matches.loc[
            ~matches.estado.isin(["CUBIERTO", "COBERTURA_PARCIAL"]), "cantidad_asignada"
        ]
        != 0
    ).any():
        raise ValueError("Asignación indebida")
    if (
        report.user_report.loc[matches.cantidad_asignada == 0, "codigo(s) asignado(s)"]
        .ne("")
        .any()
    ):
        raise ValueError("Código sin descuento en el reporte de asignaciones")
    allocated = matches[matches.cantidad_asignada > 0]
    if allocated.unidad_requerida.ne(allocated.unidad_inventario).any():
        raise ValueError("Se mezclaron unidades")
    for family, rows in allocated.groupby("familia"):
        used = stock.loc[stock.familia == family, "cantidad_asignada"].sum()
        if not math.isclose(used, rows.cantidad_asignada.sum()):
            raise ValueError(f"Desbalance en {family}")
    print(pd.crosstab(matches.familia, matches.estado, margins=True).to_string())
    print("Filas reconocidas", (matches.familia != "UNKNOWN").sum(), "/", len(matches))
    print("Inventario reconocido", (stock.familia != "UNKNOWN").sum(), "/", len(stock))
    print(
        "Prefijos pendientes",
        matches.loc[matches.familia == "UNKNOWN", "descripcion_requerida"]
        .str.upper()
        .str.split()
        .str[0]
        .value_counts()
        .head(20)
        .to_dict(),
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.resolve() in {args.inventory.resolve(), args.requirements.resolve()}:
            cli.error("El destino debe ser distinto de los archivos de entrada")
        matches.to_csv(args.output, index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
