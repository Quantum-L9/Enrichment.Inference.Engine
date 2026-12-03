# kb/ — optional reference knowledge base

`app/services/kb_resolver.py` loads every `*.yaml` file in this directory at
startup (`settings.kb_dir`, `/app/kb` in the image) and injects matching
reference fragments into provider prompts. The directory may hold no YAML;
the resolver then returns an empty context and enrichment runs unchanged.

A KB file never carries inference rules. Rules belong to the domain cartridge
that owns them (`domains/<id>/spec.yaml` `inference_rules`), are reviewed and
published with it, and are run by the generic rule engine
(`app/engines/inference/`). The former `kb/plastics_recycling.yaml` rule block
was never read (the resolver indexed `inferencerules`, the file used
`inference_rules`) and was removed under N14; its rules went to the PlasticOS
owner as proposals (cryptoxdog/IB-Odoo_19#732).

This README keeps the directory in the tree for the image's `COPY kb/` step.
