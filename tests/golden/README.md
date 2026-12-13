# Golden captures

Copy a capture folder here once you know its real root cause, and add `expected.json`:

    {"verdict": "BACKEND", "faulty_service": "sar", "is_defect": true}

After any change to prompts, YAML or model, re-run every golden capture and compare.
Only use test-system captures with no patient data.
