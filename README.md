# issue-tracer

Reproduce an issue on the MRI test system, capture only the log lines written during that workflow,
and let a local model (Ollama) find where it started. Nothing leaves the machine.

## Layout

```
issue-tracer/
├── system.yaml              machine settings: host, user, log path, Eureka, config service
├── features/                one YAML per feature (services, keywords, flow, rules, glossary)
│   └── implant-cooldown.yaml
├── shared/common.yaml       (planned) phases and glossary shared by all features
├── core/
│   ├── capture.py           SSH + bookmark/tail capture of new log lines
│   ├── eureka.py            find a service's port through Eureka
│   ├── config_reader.py     read live config values from the configuration service
│   ├── filter.py            keep feature lines, drop noise
│   ├── timeline.py          merge services into one timeline within a character budget
│   ├── analyze.py           one-shot analysis -> structured Verdict
│   ├── verify.py            check quoted evidence exists in the raw logs
│   ├── store.py             save raw logs, then the verdict
│   ├── logtime.py           shared timestamp parsing, merging, error detection
│   ├── schema.py            validates system.yaml + feature YAML at startup
│   ├── mask.py              masks patient identifiers
│   ├── router.py            picks the playbook for an issue
│   ├── phases.py            splits the run into phases + checklist, first error, handoffs
│   ├── checks.py            one small model call per phase, stops at the first failure
│   └── synthesize.py        final verdict from the phase findings
├── tests/                   pytest suite; tests/golden/ for real captures with known root causes
├── main.py                  live run
└── chat.py                  chat about a saved capture
```

## Setup

```
python3 -m venv .venv
source .venv/bin/activate          (Windows: .venv\Scripts\activate)
pip install -r requirements.txt pytest
```

1. Fill in `host` and `user` in `system.yaml`.
2. SSH key at `~/.ssh/id_ed25519`, already authorised on the target machine.
3. Ollama running with the model named in the feature YAML (`ollama list`).

## Run

```
python main.py                                     live, one-shot (the demo flow)
python main.py --mode phased                       live, phase by phase (router -> checks -> synthesis)
python main.py --replay <capture-id>               re-analyse a saved capture, no SSH needed
python main.py --replay <id> --mode phased --playbook cooldown-not-started
python main.py --mode phased --whole-workflow        # you started capturing before the first step:
                                                    # a missing early step then counts as skipped
python main.py --mode phased --stop-at-first-fault   # end the walk at the first phase judged wrong
                                                    # (default: every phase of the playbook is checked)
python validate.py features/<f>.yaml --capture <id>  # tune a YAML on a healthy capture: shows how often each
                                                    # start marker appears, and the ERROR lines to add to 'exclude'
python chat.py                                     list saved captures
python chat.py <capture-id>                        chat about one capture
python -m pytest -q                                run the test suite (fake model, no Ollama needed)
```

## Safety built in

- Region support, phase checklist, first error and handoff values are found by code, never by the model.
- Every quoted evidence line is checked against the raw logs; invented lines are removed and confidence drops.
- Remote commands quote every value; config names are validated; YAML is validated at startup.
- `mask_patterns` in system.yaml masks patient identifiers before saving, printing or prompting.
- SSH commands and model calls have timeouts; a bad model answer is retried once, then reported, never a crash.

## Data

`captures/` holds real system logs and may contain patient data. It is git-ignored: never commit or share it.
