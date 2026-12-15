# Corporate qualification

No host is certified by the portable tests. A skill importer accepting files does not prove execution access.

- Gemini Apps: import hermes-argos.zip through Skills if enabled. SKILL.md lives at the skill folder root. Use the extracted folder if required. Do not add nested archives or caches. Confirm account policy, file visibility, execution, dependency availability and download rights. No external script actions. If chat rejects operational ZIPs use a separate folder of CSVs in an approved runtime. Never bypass admin policy.
- Codex: extract into .agents/skills/hermes-argos in a trusted project. Confirm shell permissions and working directory.
- Claude Code: extract into .claude/skills/hermes-argos and invoke /hermes-argos with the input path. Shell permission is separate.
- ChatGPT: use a session with Python execution and filesystem access. Unpack the trusted release separately. If the environment cannot preserve the tree or run Python, use the local CLI.
- When a host only reads instructions, stop. Report the missing capability and provide the README commands. Do not reconstruct results with a model.

## Gemini acceptance record

1. Record account type, policy, date, approved ZIP checksum and engine version. Use only synthetic data until validated.
2. Require real stdout from verify, doctor and selftest. Record Python and package versions. Confirm offline execution and absence of Qt dependency.
3. Run examples/data in a new output location. Require two lines, three movements, one full line and one partial. X supplies three pieces. One Y is pending engineering. One piece remains missing. Confirm the folder cutoff warning.
4. Inspect all six files. Confirm the same run ID in the logs and JSON. Open Excel, review both scenarios, download an HTML draft. No confirmed decisions. Compare the demand, stock and movements JSON against a local run, excluding metadata.
5. Test a corrupt ZIP, a missing header and an altered checksum. Require failure with no report. Deny Python or a dependency. Require a stop and local fallback, with no estimated matches.
6. Test Drive export and preview in an isolated Apps Script project. Confirm tool hash, CSV paths, received cutoff and zero writes to operational records. Repeat with mismatched hashes and reject. Record operator, evidence, discrepancy and sign-off before authorizing a private pilot.

Official references

- https://support.google.com/gemini/answer/17094296?hl=en
- https://support.google.com/gemini/answer/18977944?hl=en
- https://developers.openai.com/codex/skills/
- https://code.claude.com/docs/en/skills
- https://developers.google.com/apps-script/reference/utilities/utilities
