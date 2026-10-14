# Private RUN bundle source R2

This source closes the role32 composition capacity through an explicit v2 profile containing the original v1 core plus up to two separately immutable private resource bundles. Each original role remains limited to32; the existing4MiB total source bound remains. The new private bundle is limited to64 module names,128 files and2MiB, with exact source/asset manifest, complete merged AST dependency inventory, physical origin and loader cache checks. Core module names cannot be replaced by a private bundle. The original v1 contract body is retained exactly.

The actual original bootstrap was fully read (ddcc171f…/4605B). Its only forward behavior selects primary control from core_profile for explicit bundle-v2. Original owner/source/path/hash/entry checks remain. The relative rule scope helper unwraps the original core for its old contract and then verifies the complete v2 profile through the versioned loader. Source-qualified private issuer/resource pins stay matched.

`python -B verification/bundle_data.py` runs13 pure-data/readonly scratch source checks. `python -B verification/stage_source.py` uses the real candidate source bytes with a synthetic harmless87-member base and verifies the full staged tree:32/25/32 core roles and49 private modules. No application, install, issuer, signature, key, Registry query, grant, Provider or production call is invoked. These are not actual87 Hub reception or native qualifications.

Source-only actual staging entry (Main supplies exact existing profile path/SHA, never an authority assertion):
`python -B runtime/stage_run_bundle.py --root ROOT --base-profile-path RELATIVE_PROFILE --base-profile-sha256 EXACT_SHA --staging-directory NEW_EMPTY_PHYSICAL_DIR`
It reads every original pin, creates only a new explicit staging tree, fully verifies its source/asset/dependency identities, and returns SOURCE_STAGED_NOT_INSTALLED. It never replaces10_scripts/09_configs/14_ledgers or installs API/Worker sources. A partial stage is retained and not silently overwritten. Main alone owns acceptance/publisher/use.

Mature code is fixed for applicable independent review. Previous rule-R2 review was static metadata acceptance only; it is not elevated to dynamic/runtime GO here. New native rule/source binding, actual loaded/current complete resource cut and real Job/claim/cost/window execution are remaining adoption prerequisites. They are not future receipts needed to review this code. Old scope/Root failures, charges and UNKNOWN are unchanged. FT9 kernel work continues separately.
