# Hermes Portable @VERSION@

Extract the trusted ZIP into an empty location. Work from hermes-argos. Compare the ZIP SHA-256 against a known release outside the archive before running any code. The internal manifest detects changes, not impersonation.

Use Python 3.10+ with pandas and openpyxl. Tested versions are pinned in requirements.txt. In an approved environment provision with python -m pip install -r requirements.txt or use python -m pip install --no-index --find-links WHEELS -r requirements.txt with a complete local wheel set. Dependencies are external to the ZIP. The engine makes no network calls.

    python run.py --version
    python run.py verify
    python run.py doctor
    python run.py selftest
    python tests/smoke.py
    python run.py parse "ESPARRAGO GRADO B7"
    python run.py validate examples/data
    python run.py search examples/data "ESPARRAGO GRADO B7"
    python run.py reconcile examples/data --out ../technical
    python run.py simulate examples/data --out ../coverage
    python run.py simulate ../ARGOS_Export_IA.zip --month 2027-01 --out ../january

Use a new output directory outside the skill and inputs. Omit --month for all scheduled months. Repeat it for multiple months. Exit 2 indicates failure. Capture stdout and stderr for diagnostics. Only simulate produces the complete coverage package. Read references/contract.md before interpreting technical reconciliation. Agent installation and corporate acceptance are in references/agents.md.
