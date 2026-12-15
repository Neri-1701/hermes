"""Thin adapters to the same services used by desktop and quarter reports."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from hermes.domain.models import DataSource, HermesState, LoadedDataset
from hermes.services import ReconciliationService
from contract import digest, require


def records(frame):
    return json.loads(frame.to_json(orient="records", double_precision=15))


def reconcile(frames, query=None):
    state = HermesState()
    inv = frames[4].rename(columns={"UNIDAD MEDIDA BASE": "UM"})
    req = frames[3].rename(columns={"DATA_UNIDADMATERIAL": "UM"})
    require(query or len(req), "No INS rows")
    for source, frame in [(DataSource.INVENTORY, inv), (DataSource.REQUIREMENTS, req)]:
        state.set_dataset(LoadedDataset(source, Path(source.value), frame))
    for key, value in dict(
        inventory_description="TEXTO BREVE DE MATERIAL",
        inventory_quantity="LIBRE UTILIZACIÓN",
        inventory_code="_MAT",
        requirements_description="DATA_DESCRIPCIONMATERIAL",
        requirements_quantity="DATA_CANTIDAD",
    ).items():
        state.set_mapping(key, value)
    engine = ReconciliationService()
    if query:
        return {"candidates": records(engine.search_inventory(state, query))}
    report = engine.reconcile(state)
    require(
        (report.inventory.cantidad_restante >= 0).all()
        and (report.matches.cantidad_faltante >= 0).all(),
        "Negative balance",
    )
    require(
        abs(
            report.inventory.cantidad_asignada.sum()
            - report.matches.cantidad_asignada.sum()
        )
        < 1e-6,
        "Unbalanced allocation",
    )
    return {
        key: records(getattr(report, key))
        for key in ("matches", "inventory", "requirements", "user_report")
    }


def audit(data):
    stock = {r["line"]: r for r in data["stock"]}
    demand = {r["id"]: r for r in data["demand"]}
    holds = {"L" + str(r["line"]): r for r in data["lum"] if r["held"]}
    used, base, proposed = Counter(), Counter(), Counter()
    base_stock = Counter()
    for m in data["movements"]:
        n, k, q = m["line"], m["id"], m["used"]
        row = stock[n]
        target = holds[k] if m["stage"] == "Apartado LUM" else demand[k]
        require(
            row["um"] == m["um"] == target["um"] and m["mat"] == row["mat"],
            "Unit or SAP mismatch",
        )
        require(q > 0 and not target.get("block"), "Blocked or invalid allocation")
        used[n] += q
        require(
            m["after"] >= 0 and abs(row["qty"] - used[n] - m["after"]) < 1e-6,
            "Stock overdraft",
        )
        if m["stage"] == "Alternativa Hermes":
            require(m["mat"] != target["mat"], "Invalid substitution")
            proposed[k] += q
        else:
            require(m["mat"] == target["mat"], "Unauthorized substitute")
            base[k] += q
            base_stock[n] += q
    for k, r in demand.items():
        require(
            0 <= r["alt"] <= r["left"] <= r["qty"]
            and abs(base[k] - r["full"]) < 1e-6
            and abs(r["qty"] - base[k] - r["left"]) < 1e-6
            and abs(proposed[k] - r["alt"]) < 1e-6,
            "Unbalanced demand",
        )
    for k, r in holds.items():
        require(abs(base[k] - r["held"]) < 1e-6, "Incorrect reserve")
    for n, r in stock.items():
        require(
            r["scenario_remaining"] >= 0
            and r["remaining"] >= 0
            and abs(r["qty"] - base_stock[n] - r["remaining"]) < 1e-6
            and abs(r["qty"] - used[n] - r["scenario_remaining"]) < 1e-6,
            "Unbalanced stock",
        )
    return {
        "checked_lots": len(stock),
        "checked_lines": len(demand),
        "checked_moves": len(data["movements"]),
        "status": "passed",
    }


def simulate(frames, manifest, months):
    from hermes.services.coverage import coverage

    available = set(frames[0].MES_PROGRAMA.str[:7])
    require(not months or set(months) <= available, "Period outside program")
    selected = sorted(set(months or available))
    tables, program, meta, _, descriptions, parse, *_ = coverage(
        frames, {m: m for m in selected}, contracts=manifest.get("contracts")
    )
    data = {name: records(frame) for name, frame in tables.items()}
    data["program"] = records(program)
    data["periods"] = selected
    data["summary"] = []
    data["near"] = []
    data["shortages"] = []
    grouped = defaultdict(list)
    lists = defaultdict(list)
    by_id = {}
    for d in data["demand"]:
        d["activity_ids"] = d["ids"].split(", ")
        identity = [d["key"], d["mat"] or d["desc"], d["um"]]
        d["item_id"] = digest(json.dumps(identity, ensure_ascii=False).encode())
        by_id[d["id"]] = d
        grouped[d["ship"], d["month"]].append(d)
        lists[d["key"]].append(d)
        if d["left"]:
            data["shortages"].append(
                {
                    k: d[k]
                    for k in (
                        "id",
                        "item_id",
                        "key",
                        "ship",
                        "month",
                        "mat",
                        "um",
                        "left",
                        "reason",
                    )
                }
            )
    for (ship, period), rows in sorted(grouped.items()):
        data["summary"].append(
            dict(
                ship=ship,
                period=period,
                items=len(rows),
                complete=sum(r["ok"] for r in rows),
                free_complete=sum(r["smallok"] for r in rows),
                partial=sum(r["partial"] for r in rows),
            )
        )
    for key, rows in lists.items():
        remaining = [r for r in rows if r["left"]]
        if len(remaining) == 1:
            data["near"].append(
                dict(
                    key=key,
                    id=remaining[0]["id"],
                    ship=remaining[0]["ship"],
                    month=remaining[0]["month"],
                )
            )
    data["unquantified"] = sorted(set(meta) - lists.keys())
    data["substitutes"] = []
    data["reassignments"] = []
    reserved = Counter()
    for move in data["movements"]:
        move["requires_pep_release"] = move["wh"] == "PROY"
        move["status"] = "calculated"
        if move["id"] in by_id:
            d = by_id[move["id"]]
            move.update(item_id=d["item_id"], requested=d["mat"], requirement=d["desc"])
        if move["stage"] == "Alternativa Hermes":
            move["status"] = "pending_engineering"
            move["catalog"] = descriptions[move["mat"]]
            data["substitutes"].append(move)
            reserved[move["line"]] += move["used"]
        elif move["stage"] == "Reasignación SAP":
            move["status"] = "pending_authorization"
            data["reassignments"].append(move)
        for key, text in [
            ("requested_attributes", move.get("requirement", "")),
            ("stock_attributes", move.get("catalog", move["desc"])),
        ]:
            move[key] = parse(text).attributes if text else {}
    for lot in data["stock"]:
        lot["scenario_remaining"] = round(lot["remaining"] - reserved[lot["line"]], 9)
    data["audit"] = audit(data)
    return data
