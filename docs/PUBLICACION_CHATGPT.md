# Instrucciones para ChatGPT / Codex: publicar el repositorio Hermes

Eres el agente encargado de publicar en GitHub el trabajo terminado de Hermes.
Sigue estos pasos en orden. No reescribas código ni cambies reglas del motor.
Si una verificación falla, detente y repórtalo al usuario.

## Contexto

- Repositorio local: `~/Documents/Maestría/hermes`
- Remoto: `https://github.com/Neri-1701/hermes`. **Es PÚBLICO.**
- Rama actual: `feature/bi-dashboard`, con un commit propio (`29ac5ef`) que aún no está en `main`. Los cambios de este trabajo no tienen commit.
- La rama `feature/hermes-valvulas-piloto` está en otro worktree. No la toques.

## 1. Verificar antes de publicar

```bash
cd ~/Documents/Maestría/hermes
.venv/bin/python -m pytest -o addopts='' -q          # esperado: 164 passed
git status --short
git check-ignore data/fixtures/*.xlsx data/outputs   # debe listar las tres rutas
```

Ninguno de estos archivos puede entrar al commit:

- `data/fixtures/*.xlsx` (inventarios y control de materiales SAP)
- `data/outputs/**` (CSV, Excel y resultados de ARGOS)
- `.claude/settings.local.json`
- Cualquier `*.xlsx`, `*.csv` de ARGOS, `*.pptx`, `*.pdf` o el HTML de validación generado. Este último está en el Escritorio, no en el repo.

## 2. Decisión de confidencialidad (pregunta al usuario)

Como el repositorio es público, **pregunta al usuario antes de incluir** estos archivos, que contienen datos operativos de la empresa:

| Archivo | Contenido sensible |
|---|---|
| `docs/argos-t1-2027.md` | Cobertura por barco, valores de inventario y folios. |
| `docs/presentacion/build_deck.js` | Cifras de la presentación gerencial. |
| `tests/test_sap_workbooks.py` y `tests/test_sap_matching.py` | Códigos y descripciones SAP reales. |
| `scripts/argos_quarter.py` y `.agents/skills/hermes-argos-cobertura/SKILL.md` | Nombres de barcos y contratos. |

Si el usuario no responde o no lo autoriza, publica sin `docs/argos-t1-2027.md` ni `docs/presentacion/`. Deja ambos sin seguimiento y agrégalos a `.gitignore`. Los demás archivos son código y documentación técnica y pueden publicarse.

## 3. Crear la rama y los commits

```bash
git switch -c feature/hermes-matching-argos
git add .gitignore README.md src tests scripts docs .agents/skills/hermes-audit-sap \
        .agents/skills/hermes-material-family .agents/skills/hermes-argos-cobertura .claude/skills
git status --short   # confirma que no hay datos de data/, ni .xlsx/.csv, ni settings.local.json
```

Separa los cambios en commits lógicos si es práctico. Si no, usa un solo commit con este mensaje:

```
feat: ampliar matching de materiales a 36 familias, cobertura ARGOS y validación humana

- Catálogo de 36 familias con políticas de asignación y revisión
- Regla de pared: espesor/cédula suministrado igual o mayor, nunca menor
  (bridas comparan espesor explícito o resuelto; pared igual se consume primero)
- Scripts: audit_sap, argos_quarter, argos_workbook, argos_validation
- Skills de IA: hermes-audit-sap, hermes-material-family, hermes-argos-cobertura
- 164 pruebas, incluidas las de la regla de pared
```

## 4. Publicar

```bash
git push -u origin feature/hermes-matching-argos
gh pr create --base main --title "Hermes: matching de 36 familias, cobertura ARGOS y validación humana" \
  --body-file docs/GUIA_EJECUCION.md
```

- La PR también incluye el commit `29ac5ef` de `feature/bi-dashboard`. Menciónalo en la descripción.
- **Fusiona a `main` solo si el usuario lo confirma.** Si lo confirma, usa `gh pr merge --squash` o el método que el usuario prefiera, y después `git switch main && git pull`.
- Opcional, con autorización del usuario: crea el tag `v0.5.0` y una release con el resumen del commit.

## 5. Después de publicar

- Abre el repositorio en GitHub y confirma que `data/`, los `.xlsx` y los `.csv` no aparecen.
- Reporta al usuario la URL de la PR, los commits y la lista de archivos publicados y excluidos.
