# Synthetic attribute ground truth

`attribute_ground_truth.json` contains 40 manually authored synthetic cases:
20 descriptions copied exactly from the fictional CPSE-A catalogue and 20 edge
cases. None originates from real CPSE records. Expectations are authored labels,
not AI predictions, and do not use `data/ground_truth_pairs.csv` duplicate labels.

`expected` supplies partial attribute values, units or qualifiers to verify.
`candidate_values` lists explicit alternatives; `absent` forbids unsupported
guesses, and `warnings` lists required review notices. Unlabelled attributes are
not counted as correct. All emitted candidates are additionally checked for
exact original source evidence. This is a regression fixture, not an exhaustive
precision/recall benchmark, manufacturer reference or engineering approval.

Run `.\.venv\Scripts\python.exe scripts/evaluate_attributes.py` from the project
root. Its ignored JSON output includes actual derived values and any failures.
The pytest checks also exercise import, persistence and repeated normalization
through HTTP with a temporary SQLite database.
