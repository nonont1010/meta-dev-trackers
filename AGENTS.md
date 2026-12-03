# Agents

`PYTHON=/usr/bin/python3 scripts/verify.sh` prints one line: `PASS n/n Ss` or `FAIL k/n: stages -> target/verify/<stage>/fail.txt`. On PASS, stop. On FAIL, read that `fail.txt` only.

Do not add runtime dependencies. Do not edit the upstream tracker checkouts. Do not commit unless the user asks. `src/metatrack/__init__.py` exports only `__version__`.

The contract is `spec/03-unified-tracker/contracts/api.md` and `spec/03-unified-tracker/data-model.md`.
