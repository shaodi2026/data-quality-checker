---
name: Bug report
about: Something behaves incorrectly — wrong issue, wrong score, crash, or misleading report
title: "[Bug] "
labels: bug
assignees: ""
---

## What happened

Describe the incorrect behavior. If a check produced a wrong issue or
score, say what you expected instead.

## Minimal reproduction

The smallest rule set and rows that trigger it:

```python
from data_quality_checker import QualityChecker, NotNullRule

checker = QualityChecker([NotNullRule("email")])
report = checker.check([{"email": ""}])
print(report.to_text())
```

## Actual output

Paste the real output (or the traceback, if it crashed).

## Expected behavior

What should have happened, and why.

## Environment

- data-quality-checker version: <!-- data_quality_checker.__version__ -->
- Python version:
- Operating system:
- Installed from: PyPI / source checkout

## Additional context

Anything else that helps: data size, rule DSL file if relevant
(attach or paste), whether incremental/trend features are involved.
