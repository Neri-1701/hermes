"""Hermes portable entry point."""

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from contract import ROOT, RESULT, digest, load, require
from hermes import __version__


def verify():
    m = json.loads((ROOT / "manifest.json").read_text(encoding="utf8"))
    actual = {
        f.relative_to(ROOT).as_posix(): digest(f.read_bytes())
        for f in ROOT.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts and f != ROOT / "manifest.json"
    }
    require(
        m["version"] == __version__ and actual == m["sha256"], "Integrity check failed"
    )
    return {"verified": len(actual)}


def doctor():
    require(sys.version_info >= (3, 10), "Python >=3.10 required")
    import pandas
    import openpyxl
    from hermes.services import MaterialParser

    require(
        2 <= int(pandas.__version__.split(".")[0]) < 4
        and (3, 1) <= tuple(map(int, openpyxl.__version__.split(".")[:2])) < (4, 0),
        "Unsupported versions",
    )
    MaterialParser().parse_description('TUBO DE 2" SCH 40')
    return {
        "python": sys.version.split()[0],
        "pandas": pandas.__version__,
        "openpyxl": openpyxl.__version__,
    }


def execute():
    cli = argparse.ArgumentParser()
    cli.add_argument("--version", action="version", version=__version__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in (
        "doctor",
        "verify",
        "selftest",
        "parse",
        "validate",
        "search",
        "reconcile",
        "simulate",
    ):
        p = commands.add_parser(name)
        if name in ("validate", "simulate", "search", "reconcile"):
            p.add_argument("input", type=Path)
            p.add_argument("--out", type=Path, required=name == "simulate")
        if name in ("parse", "search"):
            p.add_argument("description")
        if name == "simulate":
            p.add_argument("--month", action="append")
    args = cli.parse_args()
    cmd = args.command
    result = dict(
        version=__version__,
        timestamp=datetime.now(timezone.utc).isoformat(),
        parameters={
            k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()
        },
        hashes={},
        run_id=uuid4().hex,
    )
    if cmd == "verify":
        return result | verify()
    if (ROOT / "manifest.json").exists() or (ROOT / "hermes").is_dir():
        result.update(verify())
    result["dependencies"] = doctor()
    if cmd == "doctor":
        return result
    if cmd == "parse":
        from hermes.services import MaterialParser

        return result | MaterialParser().parse_description(args.description).to_dict()
    from operations import reconcile, simulate

    if cmd == "selftest":
        m, f, _, result["hashes"] = load(ROOT / "examples/data")
        test = simulate(f, m, None)
        require(
            [d["full"] for d in test["demand"]] == [2, 1]
            and len(test["substitutes"]) == 1
            and reconcile(f)["matches"][0]["estado"] == "CUBIERTO",
            "Synthetic regression",
        )
        return result | test["audit"]
    m, frames, sources, hashes = load(args.input)
    result.update(
        schema=RESULT,
        source=m["source"],
        cutoff=m["cutoff"],
        warnings=m["warnings"],
        missing=m["missing"],
        hashes=hashes,
        sources=sources,
        confirmed=[],
        rows=[len(f) for f in frames],
    )
    if cmd == "validate":
        result["status"] = "structure_valid"
    elif cmd == "simulate":
        result.update(simulate(frames, m, args.month))
        for d in result["demand"]:
            if d["warnings"] or d["block"]:
                result["warnings"].append(
                    f"{d['id']} {d['block']} {d['warnings']}".strip()
                )
    else:
        result.update(reconcile(frames, getattr(args, "description", None)))
    if args.out:
        from reports import export

        out = args.out.resolve()
        require(
            not out.exists()
            and not args.out.is_symlink()
            and not out.is_relative_to(ROOT)
            and not out.is_relative_to(args.input.resolve()),
            "Use a new output directory outside engine and input",
        )
        out.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            export(Path(tmp), result)
            Path(tmp).rename(out)
        return {k: result[k] for k in ("version", "run_id", "rows", "warnings")} | {
            "out": str(out)
        }
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(execute(), ensure_ascii=False, allow_nan=False))
    except Exception as exc:
        print(
            json.dumps(
                {
                    "version": __version__,
                    "error": type(exc).__name__,
                    "detail": str(exc),
                    "fallback": "Stop. Use trusted local Python with requirements.txt and repeat the same command.",
                }
            ),
            file=sys.stderr,
        )
        sys.exit(2)
