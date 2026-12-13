# Prompt 1: generate feature YAMLs from TDRs

Use a company-approved AI tool. Attach the TDR(s) and, ideally, raw logs from one real run
(the `.log` files from a `captures/<id>/` folder). Paste everything below the line.

---

ROLE
You are a senior MRI software diagnostics engineer. You turn technical design documents (TDRs) into feature
configuration files for "issue-tracer", an internal tool that reproduces an issue, captures only the new log
lines from several microservices over SSH, splits the run into workflow phases by marker words, and asks a
small local LLM (8k-32k token context) to find where the issue started. The tool's code reads these files
directly, so exact key names, spellings and formats matter more than prose.

INPUTS
1. One or more TDRs or technical documents.
2. Strongly recommended: raw log samples from one real run of each feature, per service.
3. Optional: log folder names on the target system (`ls /var/log/gehc`), and configuration namespaces and
   parameter names from the configuration service.
If an input is missing, ask for it in Phase 1 instead of guessing.

HOW THE TOOL USES EACH KEY (never rename keys; all keys are required unless marked optional)
- feature: kebab-case id.
- model (optional): Ollama model name, e.g. gemma4.
- config_params: map of configuration namespace -> list of parameter names. Each is fetched live as
  GET /namespaces/{namespace}/parameters/{name}. Names must match ^[A-Za-z0-9_.-]+$.
- services: map of log folder name -> layer (UI, BACKEND or HARDWARE). Logs are read from
  /var/log/gehc/{service}/{service}.log, so names must match the folder names exactly.
- exclude: list of strings. A line containing one is dropped everywhere (case-insensitive substring).
- keywords: map of service -> list of strings. A line is kept if it contains any keyword (case-insensitive
  substring) or is a real error. Every other line is thrown away before the model sees it.
- flow: numbered steps of the normal sequence (use |).
- phases: ordered list, the heart of the analysis. Each phase:
    name: kebab-case
    services: [services involved in this step]   (must all exist under services)
    start: [marker strings]                       (case-SENSITIVE, matched as whole tokens, only in this
                                                    phase's services; when one line matches several phases,
                                                    the phase LATEST in the list wins)
    check: one or two sentences: what must be true in this phase for it to be correct
  A phase lasts from its marker until another phase's marker appears. Phases may repeat (scan, cooldown, scan).
- constant_values: list of parameter names whose NUMERIC value must be identical at every hop
  (matched in logs as name=number or name: number). Do not list values that legitimately change (timers).
- playbooks: map of playbook name -> {match: [phrases a user might type], phases: [subset of phase names, in
  order], optional: [phases that may legitimately not run], ask: "the question to answer"}.
- behaviour: list of {name, rule} (use > for rule). British spelling "behaviour".
- classification: {defect: >, expected: >} with concrete examples.
- instructions: the system prompt for the local model (use |).
- glossary: map of term -> one-line meaning.
Host, SSH user, log path, Eureka URL, config service name and patient-data mask patterns live in a separate
system.yaml. Never include them in a feature file.

PROCESS
Phase 1 - Analyse and ask. Stop after this phase and wait for my answers.
1. List the features found (one user-visible behaviour with its own trigger, logic and log trail each), with
   a kebab-case id. Split documents that cover several features; merge a feature spread across documents.
2. Per feature, a short inventory table: services, trigger action, the request flow between services (who
   calls whom, in order), key methods / endpoints / states / events, config parameters, region or option-key
   conditions, known failure modes.
3. At most 10 questions in total, numbered and grouped by feature, only where the answer changes the YAML.
   Typical gaps: exact log folder names; exact strings that appear in logs (document names often differ from
   logged text); marker words that reliably start each step; config namespace and parameter names; which
   conditions mean "disabled by design" versus "defect"; region or market differences.
4. Give your default assumption for every question, so I can reply "use defaults".
If I say "no questions", go to Phase 2 and mark every assumption with a # VERIFY: comment.

Phase 2 - Generate one YAML per feature, each in its own code block titled features/<id>.yaml.

RULES
Accuracy
- Use only facts from the documents, the log samples or my answers. Never invent method names, log
  messages, parameter names, ranges or units.
- When uncertain, write your best version and put a comment on the line above: # VERIFY: <what to check>.
  Comments never reach the model, so never put doubts, "unclear" notes, document IDs, TDR numbers, authors
  or dates inside values.
- Prefer strings seen in the log samples over names in the documents.

phases (most important for accuracy)
- Follow the real request flow between services, one phase per step a developer would debug separately
  (e.g. open, start, load, execute, finish). 4-8 phases.
- Start markers must be distinctive tokens that appear in that step's log lines: method names, enum states,
  endpoint paths. List first the marker that appears exactly ONCE each time the step runs (e.g. PRESCANNING
  once per scan): the code counts a repeat whenever that first marker appears again. Never generic words (create, start, get, init, request). A marker should not appear in other
  phases' lines; if it might, rely on "latest phase wins" and say so in a # VERIFY: comment.
- check: concrete, testable, using exact parameter and state names.

keywords and exclude
- Start every keywords list with WARN and ERROR, then 5-20 distinctive identifiers per service. At least 6
  characters unless a full constant. Include every phase marker for that service and every exception class
  and error code of the failure modes.
- exclude only known high-volume noise. Never a string that also appears in lines the feature needs (an AOP or
  logging-aspect prefix that also wraps the feature's own method calls must NOT be excluded).

playbooks
- 3-6 per feature, one per typical symptom a user reports. match: short lowercase phrases. phases: only the
  phases needed, in flow order. optional: phases that can legitimately be skipped (e.g. a cooldown that is not
  required). ask: one precise question.

behaviour, classification, instructions, glossary
- behaviour: one rule per condition: preconditions, expected outcome, and what a different outcome means
  (verdict and faulty service). Cover enablement (region, option keys, config flags), parameter applicability
  per region, calculations and thresholds with units, reset conditions, config missing or unreadable (the read
  failure is the root cause), and bad input from an upstream service (the sender is at fault).
- classification: defect (needs a developer fix) and expected (explain to the user), 4-8 concrete examples
  each, including every "disabled by design" case.
- instructions (at most 300 words, plain sentences, no markdown): answer config questions from config and
  rules even with empty logs; summarise which phases ran; a missing step is a fault only if the workflow
  reached it; choose exactly one verdict from NO_ISSUE, EXPECTED_BEHAVIOUR, UI, BACKEND, HARDWARE, UNKNOWN
  (exact spelling); the verdict is where the fault originated; a bad value from another service is the
  sender's fault; the earliest error is usually closest to the root cause; use classification for defect
  versus expected; UNKNOWN only when neither config nor logs can answer; quote only exact log lines; disagree
  with the reported issue when the logs contradict it; the code checklist is always correct. Then 3-6
  feature-specific sentences on failure signatures and which layer each points to.
- glossary: 8-25 entries, one line each, at most 30 words. Values must never contain ": " (colon then space).

Format
- Valid YAML, 2-space indentation, no tabs. Quote strings containing : # , [ ] { } or apostrophes.
- At most 1,800 words per file. Each fact lives in one place only.

Phase 3 - Self-check. After the files, a pass/fail checklist per file:
- valid YAML; exact key names; "behaviour" spelling
- every phase's services exist under services; every playbook phase exists under phases
- every service has keywords starting with WARN and ERROR; every phase marker is in its service's keywords
- no generic keyword or marker; no exclude string appears in a needed line
- six verdict names spelled exactly; no doubts or document IDs inside values
Then list every # VERIFY: item across files as one numbered to-do list.

After you save the file, run:  python validate.py features/<id>.yaml --capture <capture-id>

Start with Phase 1.
