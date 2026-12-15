# Changelog

All notable changes to StepStitch are recorded here. Versions are repo-wide tags; the
SDK (`@stepstitch/tracker`) and the backend (`stepstitch_service`) are versioned in
lockstep per `RELEASE.md`.

## [0.15.0](https://github.com/CyKiller/stepstitch/compare/v0.14.0...v0.15.0) (2026-12-14)

0.13.0 and 0.14.0 were tagged but never published to npm or PyPI; upgrading from 0.12.x picks up the changes listed under all three.


### Features

* **api:** a status the reporter can be shown ([98c2d1e](https://github.com/CyKiller/stepstitch/commit/98c2d1e91fd7843739402cd5ea9f254f7d997eae))
* **api:** an events feed to poll for what changed ([869530d](https://github.com/CyKiller/stepstitch/commit/869530dbbb22a18acfcafe85d89b4f451216e189))
* **api:** app names and an app filter for failures ([9d2ad83](https://github.com/CyKiller/stepstitch/commit/9d2ad8396e59aab731fd0bbf5b29a93dd5a81b3e))
* **api:** link a failure to its tickets and pull requests ([e09178b](https://github.com/CyKiller/stepstitch/commit/e09178b9d1a8ae8472c316b5d30d283769382307))
* **api:** posture facts and a pageable audit log ([72e650a](https://github.com/CyKiller/stepstitch/commit/72e650a5ae445ade91dc9dabe00eba6b80b22419))
* **console:** guided first run, Setup page and a Needs you overview ([a9a7206](https://github.com/CyKiller/stepstitch/commit/a9a7206706d08273805f879126dc4fbdd7ea31c5))
* **console:** role front pages, starting with Engineering ([7f034ee](https://github.com/CyKiller/stepstitch/commit/7f034ee97a0ac032c249628a7556aa3a5207d8ce))
* **console:** Support, Security and Leadership pages ([80a7a59](https://github.com/CyKiller/stepstitch/commit/80a7a59b8e53ab6d5ca35fa5ea16754f33066913))
* **demo:** stepstitch start --demo runs a real red-to-green loop on your machine ([9e0cfcf](https://github.com/CyKiller/stepstitch/commit/9e0cfcf025fe7102d96f824551dab920d3bb03a0))
* **metrics:** time to a proven fix, claimed versus proven, and counts by app ([b1585f5](https://github.com/CyKiller/stepstitch/commit/b1585f558df9daf8de73002464665b5220687632))
* **sample:** the hosted sample leads with a fix proven end to end ([a3906f6](https://github.com/CyKiller/stepstitch/commit/a3906f6082b85f7a9bca7ea22a3dba86a4df191e))
* **sample:** the hosted sample shows every role page ([c624aad](https://github.com/CyKiller/stepstitch/commit/c624aadeec29425c71a1dc2c99382922e8195227))


### Bug Fixes

* **api:** bounded last-used read, honest refusal count, and storage-suite cases for the new SQL ([882260a](https://github.com/CyKiller/stepstitch/commit/882260a130d4fc020c0f9a21a83109cf74899fe5))
* **api:** the events feed never skips events that share a timestamp ([5f5d453](https://github.com/CyKiller/stepstitch/commit/5f5d453a2da51d26359211e8046029c88c8b7ace))
* **api:** tighten the reporter status checks ([f2b2e0c](https://github.com/CyKiller/stepstitch/commit/f2b2e0c573c324f3c24341655979014da21ede1c))
* **console:** a failure row reflows on its list's width, so it stays readable beside an open guide ([b28270f](https://github.com/CyKiller/stepstitch/commit/b28270f10739a4b3a423c4fd33eba9d87101b188))
* **console:** a page that finishes loading late can no longer draw over the page you moved to ([a405be0](https://github.com/CyKiller/stepstitch/commit/a405be08010bfa340b953d5a739aa87a73530b28))
* **console:** honest copy on the role pages, a clear message for a taken token name, and small fixes ([f1100a3](https://github.com/CyKiller/stepstitch/commit/f1100a31a178bd67b49ba99c08c2c64e2ada914f))
* **console:** on a phone, a Support answer folds the guide so the answer is not covered ([0afb09c](https://github.com/CyKiller/stepstitch/commit/0afb09cc0226c93f78050d3506e6f3bd344f16f4))
* **console:** Support reads every report and promises only what is true, plus filter, revoke and audit-download fixes ([e6b7bb0](https://github.com/CyKiller/stepstitch/commit/e6b7bb0399ff76d142084f1ac61da8c5e71b32b7))
* **console:** the How it works steps all start with a capital ([f1aa14c](https://github.com/CyKiller/stepstitch/commit/f1aa14c76b0f89ed459c85df8bcb4c5fefdeea07))
* **docs:** count the five new release-identity tests in the STATUS ledger ([954c0bd](https://github.com/CyKiller/stepstitch/commit/954c0bd8c6ff8c1256a93a9fac5acadd3ed4dfff))
* **events:** agents can page the feed, and a proven fix is never reported as claimed ([89ab125](https://github.com/CyKiller/stepstitch/commit/89ab125917dce69bf4876cd5a16111828279acc7))
* **examples:** read the whole feed, keep proven fixes fixed, and keep the proxy on this machine ([0f968a8](https://github.com/CyKiller/stepstitch/commit/0f968a8541d75511c1664e0bcea20f2823024401))
* judge proven per failure everywhere, never skip a late event, remove links with their reports, and record each token's last use ([4f8c2e0](https://github.com/CyKiller/stepstitch/commit/4f8c2e00271e122c0991e6f3b1b11cb629336a8a))
* **metrics:** first proofs survive retention; claimed counts cover the whole store ([bdc5ab3](https://github.com/CyKiller/stepstitch/commit/bdc5ab3fc62e6f2bcd63031790418b594af23c10))
* **metrics:** measure over the data the host still holds, and say where it starts ([259a8a3](https://github.com/CyKiller/stepstitch/commit/259a8a35315135923882fec99180fb643cc29974))
* **metrics:** window figures come from the whole store and say how far back the data goes ([956410c](https://github.com/CyKiller/stepstitch/commit/956410c364e5b0084431450ed0205b2ed6333578))
* **referee:** a dead app or a timed-out run is never a reproduced bug ([22b2e82](https://github.com/CyKiller/stepstitch/commit/22b2e82b24483d069a6be9ad7c014e539bfbca3a))
* **sample:** refuse every write, keep sample links on reserved test hosts, and never answer an unknown query with an empty result ([b67cd63](https://github.com/CyKiller/stepstitch/commit/b67cd63c93afbf25386cd4cdc3ee4318fefd7b2f))

## [0.14.0](https://github.com/CyKiller/stepstitch/compare/v0.13.0...v0.14.0) (2026-11-29)


### Features

* **ingest:** bound what a report can cost — size, field and rate limits ([960976e](https://github.com/CyKiller/stepstitch/commit/960976e778e6df1b7973fb489638bcc9ffa745bc))
* **referee:** five unanimous runs and a held-out test no agent sees ([831b16f](https://github.com/CyKiller/stepstitch/commit/831b16f9f051e95329ed58a58631c798282ec094))
* **referee:** schema for run counts and a held-out test (migration 0012) ([23b4e68](https://github.com/CyKiller/stepstitch/commit/23b4e68cd924513fe47814f596856e24bea999c1))
* **verify:** the CI verification path can no longer be gamed by the fixing agent ([cd6120b](https://github.com/CyKiller/stepstitch/commit/cd6120b2bc651b5d406ce62164fadfc340a05c89))


### Bug Fixes

* **ci:** release-please waits for the tag before drafting the next release ([7550ae4](https://github.com/CyKiller/stepstitch/commit/7550ae4231c206a6e71c74825646a7481c63e08e))
* **privacy:** refusals and selectors carry no paths or record data ([c65391c](https://github.com/CyKiller/stepstitch/commit/c65391c7ca9b5833da9fc6b12b002f4194fff26b))
* **referee:** narrow the held-out script type for mypy ([c5f1042](https://github.com/CyKiller/stepstitch/commit/c5f1042eb3372eca5ccf5e0feb51ec7cc0908ff3))
* **runner:** reproductions launch on Windows ([434ebc5](https://github.com/CyKiller/stepstitch/commit/434ebc5c7082bceb01483258e173893faa48e8de))

## [0.13.0](https://github.com/CyKiller/stepstitch/compare/v0.12.0...v0.13.0) (2026-11-27)


### Features

* **privacy:** agents are told which text the reporter wrote, and forged instructions are flagged ([24c98a1](https://github.com/CyKiller/stepstitch/commit/24c98a13fabf659e2e8cd0c6cf7dee6bda7b1f93))
* **privacy:** egress guard and secret detectors — agents get structure, not secrets ([b0732b4](https://github.com/CyKiller/stepstitch/commit/b0732b40dc77a2866dd501a76c988fe8e74a70fd))
* **privacy:** filesystem paths never survive ingest ([e1167ea](https://github.com/CyKiller/stepstitch/commit/e1167ea7c487d98ce51b106535c1a8d7ad6efd26))


### Bug Fixes

* **ci:** give the live loop Chromium for both Playwright pins ([38e4db7](https://github.com/CyKiller/stepstitch/commit/38e4db72c71761a7cfb91aef8f046226743292a9))
* **ci:** install the live loop's Chromium from the example that launches it ([bb029e1](https://github.com/CyKiller/stepstitch/commit/bb029e1efd54b62a86588ea5fa068d6aa20f9b96))
* **ci:** keep release-please running after a release is cut ([4071849](https://github.com/CyKiller/stepstitch/commit/4071849ba0e6ba610d116c2a39a04f4126216247))
* **cli-shim:** tell uv which Python to use, or npx start fails on a stock Mac ([dd567d9](https://github.com/CyKiller/stepstitch/commit/dd567d96101db4a34a7902ed2abfcc683694c0fb))
* **dashboard:** render a view once per navigation, not twice ([d09e6d4](https://github.com/CyKiller/stepstitch/commit/d09e6d4c92b00aec352e4080ab61165f8186f25d))
* **deps:** patch known-vulnerable Python and web dependencies ([cfcd6dc](https://github.com/CyKiller/stepstitch/commit/cfcd6dc1359e6ab384c952dc2fc49fe09fb64486))
* **infra:** declare sleepApplication in railway.json so idle services stop billing ([b1d9c17](https://github.com/CyKiller/stepstitch/commit/b1d9c17107fe57d982f4a4b67cc26b367603b04b))
* **privacy:** keep the path pass linear and selectors intact ([fa1385f](https://github.com/CyKiller/stepstitch/commit/fa1385f9f48fe3d17864f0a640c4e194661b53ec))
* **product:** sharpen proof, accessibility, and repo hygiene ([eb0c5af](https://github.com/CyKiller/stepstitch/commit/eb0c5af6d8d901b0cb8d051ac3e270f552deea93))
* **replayability:** charge templated routes once per trace ([da8dd1c](https://github.com/CyKiller/stepstitch/commit/da8dd1c0d165d57c4bbed847f9b6993f22089371))
* **security:** a reported string can no longer become code in the generated reproduction ([efbdcfe](https://github.com/CyKiller/stepstitch/commit/efbdcfe896d170a3b7dd7dc2bd0e85b4ed0dc703))
* **web:** patch Next.js RCE in next/og and clear production audit ([9afde81](https://github.com/CyKiller/stepstitch/commit/9afde815f2e2ca67ebbf92cb7324dfe02b43edb7))

## [0.12.0](https://github.com/CyKiller/stepstitch/compare/v0.11.0...v0.12.0) (2026-08-09)


### Features

* agent-scope enforcement works under OIDC — the capability gap is closed ([695914b](https://github.com/CyKiller/stepstitch/commit/695914bb92c6f96657d4b44f64ce63e3ef41ae22))
* FixProof v2 — proof-carrying fixes with offline verification ([7aab26c](https://github.com/CyKiller/stepstitch/commit/7aab26c7857dafea563d54c65b5ac0f68707ee4c))
* **fixproof:** close the trust chain — cryptographic signatures, mandatory bindings, protected policy ([d9943d0](https://github.com/CyKiller/stepstitch/commit/d9943d017ff93b570b2332babbb9395b5e67894a))
* one unified workflow status on every trace — state, meaning, next action ([10a4364](https://github.com/CyKiller/stepstitch/commit/10a436407c0e49e72fbca6e8c557e226fc368d0c))
* PCI account-data defense-in-depth — hostile fixtures, Luhn labeling, advisory-detector seam ([bf3cf70](https://github.com/CyKiller/stepstitch/commit/bf3cf70d5cb0c92beb91a6a12dc09dc89a8c0978))
* Reproduction Success benchmark corpus with ready, refusal, determinism, and intended-red gates ([6da0172](https://github.com/CyKiller/stepstitch/commit/6da0172bd5fc7cc090a53a162bd6058e9c395f3c))
* stepstitch init — guided first-run wiring with idempotent uninstall ([09cd7e2](https://github.com/CyKiller/stepstitch/commit/09cd7e29abef712a3347400e1cf5a2b5525f767f))
* **web:** restructure around the two pillars and add a verify-it-yourself page ([f02af4e](https://github.com/CyKiller/stepstitch/commit/f02af4e73baff1756f5651de804a7de01a1fc585))


### Bug Fixes

* demo execution 404 raises HTTPException, satisfying the dict return type ([f05968f](https://github.com/CyKiller/stepstitch/commit/f05968fc91d97ec10f8a1dbd52d00b5f57952da0))
* **fixproof:** the merge flow is executable and the crypto rejects small-order forgeries ([2d5ae27](https://github.com/CyKiller/stepstitch/commit/2d5ae276ac07c709ea6f155feb8e72a8593c9dae))
* **packaging:** PEP 639 SPDX license metadata — and the wheel now carries the license text ([64decd9](https://github.com/CyKiller/stepstitch/commit/64decd9b55bce991f44c7879cbf8a2d170632b67))
* **packaging:** the pinned Python satisfies requires-python — uv sync works clean ([8a80f95](https://github.com/CyKiller/stepstitch/commit/8a80f9567e8060455c02ce255f85c729536e576a))
* regenerate the demo dataset — Luhn labels the synthetic account numbers as numbers, not cards ([83aa63b](https://github.com/CyKiller/stepstitch/commit/83aa63b47af9f760ef4dd3eaeebb30ef0155f387))
* retract MRM applicability claims and gate publication behind human approval ([f9b0290](https://github.com/CyKiller/stepstitch/commit/f9b0290a375e6654023349a2fe0b456f37e70e89))
* the release gate tests the commit it publishes ([80c0d8a](https://github.com/CyKiller/stepstitch/commit/80c0d8a6628987d3e528ba3a40e96e4d9b0f3154))
* the replay proof expects head 0010 and asserts its columns landed ([02287db](https://github.com/CyKiller/stepstitch/commit/02287dbdf7461bc85f8671e1fc719bb955be2df2))
* verify.mjs reports its measured outcomes on a fresh socket ([d8c4f57](https://github.com/CyKiller/stepstitch/commit/d8c4f574e0e6d53787b41e0025669387ff8817b7))
* **web:** clear four high-severity production findings and gate the audit in CI ([206f9cd](https://github.com/CyKiller/stepstitch/commit/206f9cd01455de44014a5f152401e0573243a989))
* **web:** drop the deprecated Edge Runtime from the OG image route ([8278831](https://github.com/CyKiller/stepstitch/commit/82788319de25309cda638a3f2e5e861a4ff959df))
* what publishes is what was tagged, and unit tests stop probing the machine ([632db03](https://github.com/CyKiller/stepstitch/commit/632db0370cdbb059488edacc7f079bcf555b5b03))

## [0.11.0](https://github.com/CyKiller/stepstitch/compare/v0.10.0...v0.11.0) (2026-08-07)


### Features

* **ci:** the financial chain, executed end to end with no mocks ([eedd440](https://github.com/CyKiller/stepstitch/commit/eedd4402f9c171395642abc60f55fdb480410039))
* **cli:** stepstitch policy verify - the tenant fixture validator ([d80ed60](https://github.com/CyKiller/stepstitch/commit/d80ed609ab981cc8feac9ea97c2ff5e8365d2ff0))
* **host:** draft / ready / reproduced / confirmed_fixed, and the missing prerequisite by name ([86aee2d](https://github.com/CyKiller/stepstitch/commit/86aee2dc87a093535d5eadacf280f698d48b5306))
* **service:** financial-services-strict — the deny-by-default capture profile ([469de1b](https://github.com/CyKiller/stepstitch/commit/469de1b704cc01bb3a4d585d2a52fec7fafa2a3d))


### Bug Fixes

* close six defects this release's own audit found ([0c35997](https://github.com/CyKiller/stepstitch/commit/0c359977d28461dd440a42b2de1b6f14b9ce1265))
* enforce the truthfulness policy across the whole repository, not 11 files ([9f3726f](https://github.com/CyKiller/stepstitch/commit/9f3726f7627d14c40fd21d0b135f269b56b4c3df))
* guard all four ledger rows, not two ([429ae83](https://github.com/CyKiller/stepstitch/commit/429ae83db1a609404b06ae66daa526358f317f7b))
* **host:** the browser probe must not block the event loop ([f72c2c9](https://github.com/CyKiller/stepstitch/commit/f72c2c99dab942b6807889757f44e00bc9220d06))
* **host:** the scrub editor actually saves, and strict tenants can scope their allowlists ([93d75d8](https://github.com/CyKiller/stepstitch/commit/93d75d839ef5ab8b0b2040e28fe113e75711860b))
* **service:** unknown ingest keys 422 at the door, and strict-schema scrub primitives ([f336569](https://github.com/CyKiller/stepstitch/commit/f336569d1741a0147b9eac33d8f687d7377ee283))
* **web:** a claim registry, and a demo whose red-to-green was actually measured ([b97d363](https://github.com/CyKiller/stepstitch/commit/b97d363b86fc2311f04fb775ad12e00e3e3cdce2))
* **web:** the contact form never fakes success, and production proves its relay ([e0432a1](https://github.com/CyKiller/stepstitch/commit/e0432a18605c87cd558e67e0462ca91900917e5b))

## [0.10.0](https://github.com/CyKiller/stepstitch/compare/v0.9.1...v0.10.0) (2026-07-31)


### Features

* **cli:** stepstitch start --connect — the command the error message promised ([b35d823](https://github.com/CyKiller/stepstitch/commit/b35d82383107f050f60c34cc54183124bc459cd7))
* **connect:** find the CLI, then let it actually call the tools ([ee9a57e](https://github.com/CyKiller/stepstitch/commit/ee9a57e89917947d2af4d38ba7ab2ed90b198c46))
* **connect:** least-privilege agent connection that actually connects ([5322904](https://github.com/CyKiller/stepstitch/commit/5322904097f4aa38e1a286184e270f6f5b50aa8e))
* **diagnostics:** depth from the reproduction, not from the reporter ([4acaddb](https://github.com/CyKiller/stepstitch/commit/4acaddb5ee613869c05838418009fecf85b698aa))
* **diagnostics:** four signals from the trace, and a proof that measures something ([765b8eb](https://github.com/CyKiller/stepstitch/commit/765b8ebfc1736d9093429dc929f183dcd6ee79db))
* **host:** the envelope is stored with the freeze and enforced at verification ([3068d38](https://github.com/CyKiller/stepstitch/commit/3068d38ba1b3f56d6bad54b450b562b19b9c397b))
* **packet:** one handoff, and a privacy claim that stops being wrong ([2879fe7](https://github.com/CyKiller/stepstitch/commit/2879fe70783eb486540aff92ff2c351e946697df))
* **runner:** a missing browser is refused before anything is launched ([68e4d3f](https://github.com/CyKiller/stepstitch/commit/68e4d3f5dd375dfdfcb898b850ac61599ec5daaa))


### Bug Fixes

* **claims:** the packet stops contradicting its own posture, and the replay script stops being dangerous to run ([ed8ee53](https://github.com/CyKiller/stepstitch/commit/ed8ee5370ad39fedd950f00f8883ed1302280728))
* **connect:** stop shipping the anti-pattern the scope fix just removed ([34a29cc](https://github.com/CyKiller/stepstitch/commit/34a29cc6c8aa27204c7fe5367084afc30e4b75d0))
* **diagnostics:** claim what the architecture proves, and nothing more ([7257a7c](https://github.com/CyKiller/stepstitch/commit/7257a7c2a256367b8672612816a345c25042c286))
* **diagnostics:** hold reproduction evidence to the bar production evidence gets ([2244217](https://github.com/CyKiller/stepstitch/commit/224421754acd28d349614aaa7704fe3f712818ea))
* **diagnostics:** ship the application's exception, not the test's assertion ([b173fee](https://github.com/CyKiller/stepstitch/commit/b173feed650d6dc75ff449c6fdf95b301ebfa9e3))
* **diagnostics:** the execution envelope was a run id wearing a fingerprint's name ([c420952](https://github.com/CyKiller/stepstitch/commit/c4209528d41ee1e3798e6aca6df9272a756b3aaa))
* **diagnostics:** the snapshot carried the raw URL it promised not to ([4e6351c](https://github.com/CyKiller/stepstitch/commit/4e6351cd7606d3b3fc3b5685e930e567a7043786))
* **diagnostics:** the stored envelope record now explains a trusted mismatch ([bdd7873](https://github.com/CyKiller/stepstitch/commit/bdd7873f77ec01846c4f5c399b04adabc71c2325))
* **host:** an envelope mismatch is a refusal, not a server fault ([772e0dc](https://github.com/CyKiller/stepstitch/commit/772e0dccd5de288b29db5c504a7c75bb3254c3c0))
* **host:** deleted means deleted, diagnostics included ([e30df53](https://github.com/CyKiller/stepstitch/commit/e30df53371fe92ec0a5854f2238dad1b7a38a6fd))
* **migrations:** 0009 must survive being replayed over a bootstrapped schema ([6e1dff4](https://github.com/CyKiller/stepstitch/commit/6e1dff4501764e6a773339448410265dacceb848))
* **release:** make the stranger check reliable, and write down the procedure ([1abe6c5](https://github.com/CyKiller/stepstitch/commit/1abe6c54eb4cc83b723eecdb8158cf49c5bcc2a2))
* **runner:** a missing browser is a fact about the machine, not the app ([d07b127](https://github.com/CyKiller/stepstitch/commit/d07b127e63e49f54d31915d61a78bc895d04e778))
* **runner:** a relative project dir silently found no tests on Python 3.11 ([b8739a5](https://github.com/CyKiller/stepstitch/commit/b8739a5cb847b328129780fde9cf94641a41b873))
* **runner:** record the browser that runs, not the package that ships it ([cb82d85](https://github.com/CyKiller/stepstitch/commit/cb82d85b99ad8deca427213617bb8ed31ddd2402))
* **scripts:** make the inert gate say why, not just that it failed ([0706632](https://github.com/CyKiller/stepstitch/commit/0706632fd8ea18f5986e6b6b30b5abedc5e544ea))
* **scripts:** the inert gate never ran, because it hardcoded a laptop's venv ([58ebf96](https://github.com/CyKiller/stepstitch/commit/58ebf96e607591a5e098e988e378f0f637bf6e0e))
* **service:** an unexecutable footstep can no longer wear a grade A ([2541835](https://github.com/CyKiller/stepstitch/commit/2541835525426919613235c9faaf0598789d192b))
* **tests:** satisfy mypy on the replay-script loader ([1e5695e](https://github.com/CyKiller/stepstitch/commit/1e5695e91bc007cf42df7fa0f9eb581b30a29ca6))

## [0.9.1](https://github.com/CyKiller/stepstitch/compare/v0.9.0...v0.9.1) (2026-07-30)


### Bug Fixes

* **release:** let a dispatch name the version it publishes ([68a15d8](https://github.com/CyKiller/stepstitch/commit/68a15d8916a04b340b8413c51077bf63525e0cb4))
* **release:** publish the launcher people were told to run ([e6fca31](https://github.com/CyKiller/stepstitch/commit/e6fca319e62e031facc5e99e2fca962071253c7b))

## [0.9.0](https://github.com/CyKiller/stepstitch/compare/v0.8.0...v0.9.0) (2026-07-30)


### Features

* **agent:** close the loop — the agent fixes, StepStitch judges ([7c706bf](https://github.com/CyKiller/stepstitch/commit/7c706bfde987cc94063f94741ad51a6cff51cfda))
* **ci:** a clean-install gate that executes the quickstart's promises ([99e776d](https://github.com/CyKiller/stepstitch/commit/99e776d642ace4935265f582b2223eedf87e9239))
* **core:** measure the red run and make reproductions configurable ([71cd6c4](https://github.com/CyKiller/stepstitch/commit/71cd6c462fccf6a6c01d0d690e1bf1e93a6799f0))
* **demo:** serve the real console publicly over synthetic data ([02be1c6](https://github.com/CyKiller/stepstitch/commit/02be1c668d77c324186c3233a291192db98d8fc5))
* **evidence:** say how we know, not just what we found ([b9e23c0](https://github.com/CyKiller/stepstitch/commit/b9e23c0e4161262b2f125c38d3dd133713515238))
* **examples:** add TinyTransfer, a runnable proof of the privacy claims ([df615fb](https://github.com/CyKiller/stepstitch/commit/df615fb955adb334e97a86137bfbce0f0d41437f))
* **install:** add stepstitch doctor and a first-run path that explains itself ([1392a33](https://github.com/CyKiller/stepstitch/commit/1392a3396729741fad0fcb54e8e9b8a67028eb8f))
* **install:** the npm shim behind 'npx stepstitch', measured before locked ([42093db](https://github.com/CyKiller/stepstitch/commit/42093dbad5ded70ad9a0bc47196743039216adba))
* **local:** connect your app without copying a token ([98a6706](https://github.com/CyKiller/stepstitch/commit/98a6706ac4314aceb888fe0d8ce1b161a15cf14f))
* **local:** doctor speaks local mode, and CI proves the first run ([78261f3](https://github.com/CyKiller/stepstitch/commit/78261f36767a65ea1bdcc87fe6fd523e4ca84c2a))
* **local:** stepstitch start — a dashboard in one command, no token pasting ([9dbd802](https://github.com/CyKiller/stepstitch/commit/9dbd8028c43b954d285bff89afa6dae838cb7598))
* **repro:** one button, one command, and three bugs the demo found ([6142c3f](https://github.com/CyKiller/stepstitch/commit/6142c3fe0059b7ccd5fd98da2df47c6edc463a16))
* **runner:** execute a reproduction locally, and refuse to guess ([6985e96](https://github.com/CyKiller/stepstitch/commit/6985e969d848719d788ddd313f7d516d668adfbf))
* **sdk:** ship the Report a problem widget, framework-agnostic ([46d8a3e](https://github.com/CyKiller/stepstitch/commit/46d8a3ee98c88d7a0c2fb0c3e5de2328b7ca96ec))
* **server:** a SQLite local store behind the same seam Postgres serves ([1476b10](https://github.com/CyKiller/stepstitch/commit/1476b10964e6627b14fe0370a2a9469452c43f5a))


### Bug Fixes

* **ci:** deployment has one owner, and verification replaces pretending ([16d6eb5](https://github.com/CyKiller/stepstitch/commit/16d6eb5f379445029527d8ba00a57a6392b2a188))
* **ci:** install what the new gates actually need, and stop the count from moving ([ca3bff3](https://github.com/CyKiller/stepstitch/commit/ca3bff3b2103fe62aabd33de2af1e83737b6be93))
* close the three verified gaps between what we claim and what runs ([719ae57](https://github.com/CyKiller/stepstitch/commit/719ae5714bf1bb3de83bf9d7d8b2b7859c67ec3a))
* **docs:** a quickstart that works on a clean machine, in the order shown ([1477835](https://github.com/CyKiller/stepstitch/commit/1477835b00292ce7bca4ca7823aa573a5488c282))
* **mcp:** the stdio server was broken on the current SDK ([235078b](https://github.com/CyKiller/stepstitch/commit/235078bb3c7ae96a4457d984973fec23cd18ca02))
* **packaging:** declare the package typed, or the shims resolve to nothing ([a9ceb3b](https://github.com/CyKiller/stepstitch/commit/a9ceb3b080855650574f2aa16ddb1946a1bde1bf))
* **sdk:** CJS-flavored declarations so typed require() consumers resolve ([bcd4b9b](https://github.com/CyKiller/stepstitch/commit/bcd4b9b8edc0c64da0739107a5391f12cb0ecc31))
* **web:** correct six inaccuracies in the marketing site ([cbba3fe](https://github.com/CyKiller/stepstitch/commit/cbba3fea43422aca0629e0533f587d6771547867))
* **web:** earn the word 'live' — provenance-truthful copy in every state ([7958058](https://github.com/CyKiller/stepstitch/commit/79580587557f1c85d4bd0cb156cd3a6a1c3f118f))

## [0.8.0](https://github.com/CyKiller/stepstitch/compare/v0.7.0...v0.8.0) (2026-07-26)


### Features

* **server:** rebuild the console as a dashboard — overview, plain language, shape-first ([#52](https://github.com/CyKiller/stepstitch/issues/52)) ([fb62332](https://github.com/CyKiller/stepstitch/commit/fb62332cfe0c4ef06aa8b2b45e6e337956072179))


### Bug Fixes

* **docs:** let release-please bump the release named in STATUS.md ([#65](https://github.com/CyKiller/stepstitch/issues/65)) ([f9b46e2](https://github.com/CyKiller/stepstitch/commit/f9b46e23c0510fc47397695c5cad2efafd3fcecb))
* **hooks:** scope the authorship gate to commits not already on the remote ([e7b2519](https://github.com/CyKiller/stepstitch/commit/e7b2519ebacf0ead3b604ce541186961f2d55e97))

## [0.7.0](https://github.com/CyKiller/stepstitch/compare/v0.6.0...v0.7.0) (2026-07-26)


### Features

* **service:** connector platform — GitHub, Linear, Slack + Safe Agent Packet ([78afb33](https://github.com/CyKiller/stepstitch/commit/78afb3385d545109dac397e67c9a1df0ca2c5570))
* **service:** failure shapes — cluster traces by structural fingerprint ([afb242a](https://github.com/CyKiller/stepstitch/commit/afb242ab25bc7279302e54f7776b725ba18f496c))
* **web:** drop the pricing frame, surface the console board ([023fa9c](https://github.com/CyKiller/stepstitch/commit/023fa9cd73b74930f3a7ba301cdd19c8dbd2a919))
* **web:** positioning reframe — moat-led hero + 'New in 0.6' section ([645f2a8](https://github.com/CyKiller/stepstitch/commit/645f2a87fb3defff32ac1b399c273daeb7e9ae8b))


### Bug Fixes

* **web:** match the console's plain wording on the site board ([10d52f7](https://github.com/CyKiller/stepstitch/commit/10d52f7b8b7aea12125c2ab09c2eece380349d5a))
* **web:** remove the duplicated footer link ([63d94ff](https://github.com/CyKiller/stepstitch/commit/63d94ffb7bf73a9da85a07b8bc71acb089aa36a6))
* **web:** single-source the released version so the site cannot go stale ([4f28465](https://github.com/CyKiller/stepstitch/commit/4f2846535977753ac732df557b4e0ff79621a238))

## [0.6.0](https://github.com/CyKiller/stepstitch/compare/v0.5.0...v0.6.0) (2026-06-28)


### Features

* Evidence Attestation + Fragility Radar (0.6.1, 0.6.2) ([c3e0d47](https://github.com/CyKiller/stepstitch/commit/c3e0d47fb54877c7fde6cc99e448848be698d564))
* Fix Memory — structural match against the verified-fix corpus (0.6.0) ([ad9bc19](https://github.com/CyKiller/stepstitch/commit/ad9bc19ce288d9d6e5072bba32a309572f72ce98))
* **web:** surface the 0.5.0 operator console on the site ([e1db202](https://github.com/CyKiller/stepstitch/commit/e1db20270720ac5519dd69708587045b8c7c02c9))
* **web:** surface the 0.6.x agent tools on the site ([59f2568](https://github.com/CyKiller/stepstitch/commit/59f2568e703c0c99521e992924768a30a2821a5e))

## [0.5.0](https://github.com/CyKiller/stepstitch/compare/v0.4.2...v0.5.0) (2026-06-28)


### Features

* **dashboard:** governed config console — agent scoping, scrub editor, audit ([02da6e8](https://github.com/CyKiller/stepstitch/commit/02da6e865d16430ac91a609da9abb62aedb6ccda))
* product wrapper — evidence cockpit, red-to-green demo, buyer pages ([6fa4a60](https://github.com/CyKiller/stepstitch/commit/6fa4a6063e976a673e1674f4efb2a1077370c34b))
* **web:** audience-altitude homepage, sharpened comparison + launch copy ([659eff2](https://github.com/CyKiller/stepstitch/commit/659eff21132a4cebbca9740dc766b41a7e6f259c))
* **web:** surface enterprise capabilities, fix credibility + taste gaps ([18f9f48](https://github.com/CyKiller/stepstitch/commit/18f9f488775d7e6b84582d5ba42843c5ac738e49))


### Bug Fixes

* **ci:** green up main — bump SDK test node to 20, type the /demo bundle ([b3f6b0c](https://github.com/CyKiller/stepstitch/commit/b3f6b0cabf9989d025457b64aff465a2f5a3d6ca))
* **compiler:** read exception class from error_type, not the dropped name key ([42c05c1](https://github.com/CyKiller/stepstitch/commit/42c05c16a841441c030d32b4fa63a85939525d6c))
* **service:** align pyproject version to 0.4.2 (lockstep with SDK) ([3d8cd2c](https://github.com/CyKiller/stepstitch/commit/3d8cd2ce28dbf8edc8895b38ffb0112c448ae9af))
* **service:** bump pyproject version to 0.4.2 for lockstep with SDK ([4f0b898](https://github.com/CyKiller/stepstitch/commit/4f0b89896a9a02a56d836ea8b67e67e1eaa7ea81))
* **web:** guard contact email validation against ReDoS; add npm badge ([04d3b0c](https://github.com/CyKiller/stepstitch/commit/04d3b0c610f071841f9650d895dbbd7f3f143366))
* **web:** ReDoS guard on contact email + npm badge ([38cfc97](https://github.com/CyKiller/stepstitch/commit/38cfc97f9d070fa29993f50da7d595a60e5a2e59))

## v0.4.2 — First public npm release

- **Published to npm as `@stepstitch/tracker`**, provenance-signed and built by CI.
- **Added `repository`, `homepage`, and `bugs` metadata** to `package.json` — required for
  npm provenance attestation (sigstore verifies the declared repo) and surfaced on the
  npm package page. (v0.4.1's publish was rejected for the missing `repository` field.)

## v0.4.1 — First public npm release

- **Published to npm as `@stepstitch/tracker`.** First release available on the public
  registry, provenance-signed and built by CI from a clean, gated pipeline.
- **Correct ESM resolution.** SDK barrel exports now use explicit `.js` specifiers so the
  published ESM build resolves correctly under Node's native module resolution.
- **Project-branded README.** npm-facing README leads with the StepStitch header, status
  badges (CI, CodeQL, release, license, website), and StepStitch-only branding.

## v0.4.0 — Financial-services support pack

- **Positioning sharpened: issue-to-repro infrastructure, not session replay.** README +
  npm description now lead with privacy-safe debugging evidence and reproducibility
  (scrubbed timeline → diagnostics → replayability → Playwright repro), explicitly
  distinct from the crowded session-replay/observability category.
- **Financial-services support pack.** Added sanitized ServiceNow, Salesforce, and
  Genesys draft previews for Copilot/Power Platform workflows. StepStitch still sends
  nothing and holds no system-of-record credentials.
- **Sanitized frontend diagnostics.** The SDK and backend now preserve useful API/error
  structure (status, method, endpoint template, exception type, source path, line,
  build/release metadata) while raw logs, messages, stacks, bodies, headers, cookies,
  screenshots, page text, input values, and full URLs remain forbidden.
- **Copilot tool expansion.** Added `GetDiagnosticSummary` and
  `CreateFinancialServicesExportPreview` to the read/draft-only OpenAPI pack, with docs
  and policy updates for generic regulated support operations.
- **Golden-path acceptance test** (`service/tests/test_golden_path.py`) — one hostile
  report flows through the whole product (ingest+scrub → list → read → summary →
  privacy-posture → export-preview → compile) as the executable definition of done.
- **Completion ledger** (`docs/STATUS.md`) — maps every plan item to status + proof,
  and names the exact (credential/decision) unblockers for the remaining gated work.
- **Architecture: StepStitch core, integrations via Copilot.** Documented the chosen
  topology — StepStitch exposes sanitized reads + a flat draft; a Copilot Studio agent
  reaches ServiceNow/Salesforce/Genesys workflows through Microsoft's **native
  connectors** and governed Power Platform flows (StepStitch builds no outbound send
  layer, by design). New `copilot/SETUP.md` (agent blueprint)
  and `copilot/connector-field-map.md` (draft → native-connector field maps); refined
  `system-prompt.md` / `action-policy.md` to make the native-connector create explicit.

## v0.3.0 — Enterprise evidence layer

**Intent.** v0.1–v0.2 proved the *privacy* half: structural-only capture, consent, the
deterministic Playwright compiler, audited admin reads, right-to-delete, split
retention, the org-wide kill switch, and supply-chain artifacts (SBOM, SRI, signed
tags). v0.3.0 adds the *trust + usefulness + governance* half so StepStitch reads as a
privacy-safe support-to-engineering evidence layer for regulated digital operations —
not just a bug tool.

### Added (backend, `service/stepstitch_service/`)

- **Server-side scrubber** (`scrubber.py`) — the NPI trust boundary. Runs on every
  ingestion before storage, independent of the SDK. Redacts SSNs, card/account numbers,
  phone, email, DOB-like dates, long numeric IDs and raw URLs from free text;
  re-templates routes; strict-allowlists metadata; drops forbidden keys (request/response
  bodies, console, headers, cookies, screenshots, dom). `reject_on_forbidden` turns a
  leak signal into HTTP 422. Per-trace report returned on ingest + stored at
  `trace_metadata._scrub`.
- **Replayability engine** (`replayability.py`) — deterministic 0–1 score, letter grade,
  and warnings from structural footsteps; surfaced on `GET /session/{id}`, a dedicated
  `/replayability` endpoint, and the compiled repro header.
- **Deployment profiles** (`profiles.py` + `profiles/*.json`) —
  `financial-services-enterprise` (default), `healthcare-strict`, `internal-enterprise`,
  `open-source-default`. A profile can only tighten the NPI boundary.
- **Draft-only integrations** (`integrations/`) — sanitized, flat ServiceNow incident
  and Salesforce case drafts built from a `TraceSummary`; no live API calls.
- **Copilot-safe surface** — `GET /session/{id}/summary`, `/privacy-posture`,
  `POST /session/{id}/export-preview` (all admin-only, audited) + `copilot/`
  (`openapi-v2.json`, `action-policy.md`, `system-prompt.md`).
- **Compliance evidence** (`compliance.py` + `scripts/generate_compliance_evidence.py`)
  — `COMPLIANCE-EVIDENCE.md` generated from the live scrub policy; drift-guarded.

### Notes

- **SDK runtime is functionally unchanged** — `src/` redaction/tracker logic is the same
  as v0.2.0; only `SDK_VERSION` bumped (lockstep). The SRI hash changes only because the
  stamped version string changed; the redaction-proof suite is unchanged and green.
- **Backward compatible.** `create_stepstitch_router(...)` gains an optional
  `scrub_policy` (defaults to the strict financial-services posture). Existing callers
  get server-side scrubbing automatically with no signature change.
- Tests: 76 backend (`service/tests`) + 18 SDK (`tests/`), all green; `ruff` clean.

## v0.2.0

- Org-wide kill switch (`capture_enabled`) and split-retention `purge_expired_traces`.
- SBOM, SRI, signed-tag release runbook; live Chromium repro proof.

## v0.1.0

- Privacy-by-default footsteps SDK + deterministic Playwright compiler + decoupled
  router factory.
