# Public portfolio data contract

`profile.json` and `projects.json` are static public files, not interactive APIs. Version `1.1` extends the F0 `1.0` objects: existing field names, IDs, URLs, status labels and technology arrays remain. Consumers should ignore unfamiliar fields. A future breaking change requires a major-version change; editorial changes do not by themselves change the contract version.

The visible portfolio and the catalog describe the same claims. Project IDs and canonical URLs are stable; `status` preserves the displayed F0 label. `lifecycle` provides a machine-readable classification: `concept`, `personal_project`, or `learning_lab`. `personal_project` identifies scope, not completion or deployment. No project is classified as demonstrated or deployed without supporting evidence.

`business_question`, `methodology`, `contribution`, `tool_scope`, and `limitations` describe the visible case study; proposed work is explicitly labeled. `technologies` is the legacy display list, while `tool_scope` qualifies whether tools are proposed or explored. `results` is an empty array when no measured result is public; F1 validation rejects nonempty results until a sourced measurement contract is introduced. No numbers are inferred from its absence.

Each `evidence` item includes a stable `id`, `type`, `title`, public `url`, `claim_ids`, `level`, and `verification`. A case-study link supports the existence of the description; it does not independently prove an implementation or outcome. `planned` means a proposed method; `self_reported` means a personal account. `public_documented` and `public_reproducible` are reserved levels for future documented and reproducible evidence, respectively, and are not assigned to these projects. Levels are descriptions, not trust scores. `verification: not_independently_verified` explicitly limits the claim. No external code, dataset, or measured outcome is asserted.

Profile `competencies` are self-reported areas reflected on the homepage, not certifications. `last_reviewed` is the date of an actual editorial review, not a build timestamp. Fields in this version are required for current records; no null values are used. New optional fields may be omitted until evidence exists. Internal evidence links target case-study sections; no private data or credentials belong in these files.

## Migrating a 1.0 consumer

The endpoint URLs and legacy fields, types, IDs, values, and meanings are unchanged in this release, but the `schema_version` value is now `1.1`: a consumer requiring an exact `1.0` string will reject it. Before deploying F1, update such consumers to explicitly accept both `1.0` and `1.1`, continue reading the existing fields by name, and ignore unfamiliar additive fields. Consumers should reject unknown major versions and treat the 1.1 fields as unavailable when reading 1.0. No alternate 1.0 endpoint is provided. Compatibility with unknown external consumers cannot be confirmed from this repository.
