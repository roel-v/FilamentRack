# Filament Rack releases

The supported command is `tools/release.py`. It expands the existing typed manufacturing and preview declarations,
builds actual geometry and comparisons, and seals one independently verifiable release bundle. Build, verify, preview,
publish-plan and rehearse-publish are local. `publish` also stays local unless `--execute` is supplied. The publisher
uploads a reviewed bundle to an existing GitHub repository; it never creates a repository or pushes source. No command
contacts a printer or starts a print.

## Inputs and source ownership

The editable source remains this design in Personal Designs, with its existing design IDs. The source archive is an
immutable generated snapshot, not a second editable master. It contains the models, release commands, pinned shared
helpers, a comparison profile generator, dependency lock and BOSL2/common libraries. It runs without the personal library registry
or the parent ParametricDesigns checkout. Attribution is in `release/ATTRIBUTION.md`.
The source archive includes the optional SCADMaxx entry point and its dynamic Customizer; see
`docs/workflows/filament-rack-customizer.md`. Manufacturing builds continue to use the standard `.scad` entry point.

`release/definition.json` selects supported prebuilds, comparison profiles, label examples, preview settings and printer
reservations. Existing `Prebuild`/`AssemblyKit` and preview declarations supply stable artifact identities and membership.
The website derives its choices and estimate associations from the resulting manifest. Do not manually add download
filenames to the HTML. Label-free IDs cannot be silently reused for labeled prebuilds.

- `recommended`: 36 M1 kits; 193 distributed STLs; 399 total manufacturing/comparison meshes; 54 previews;
  796 comparison cells, including exact label examples.
- `smoke`: one vertical chamfered one-bay clip kit; five distributed STLs; nine total meshes; ten previews;
  sixteen actual comparison slices. This is a small end-to-end rehearsal, not the complete catalog.

The planner assumes a rectangular array of identical bay counts. Upright racks join along rows,
flat racks along columns. Each join takes one clip or one additional glued block.
Clip ZIPs contain four positions and the clip. Glue ZIPs contain four positions for each of two
layouts, with no clip. Only required files appear in the calculated list.

Counts are calculated by the command. The figures above document the initial definition, not a second matrix.

## Reference environment and paths

Use Python 3.14.2 and `uv sync --locked` with the included `pyproject.toml` and `uv.lock`. Exact tool installation,
library, helper and installed preset hashes are recorded in `release/toolchain.lock.json`. Tool binaries are not distributed.
The initial reference uses OpenSCAD 2026.09.27 with Manifold and Bambu Studio 02.08.02.61. Tool or dependency changes
require an intentional lock update and a new rehearsal; installed newer versions are not silent substitutes.
The included `.gitattributes` uses LF for authored text and preserves original bytes for pinned helpers across
Windows/Linux checkouts. Build committed releases from a matching clean checkout; do not normalize pinned inputs.

Keep machine paths in a local bindings JSON outside the source tree. It contains `tools` entries named `openscad`,
`bambu`, `xmlstarlet`, and `dependencies` entries named `BOSL2-master`, `common`. Tool values point to executables;
dependency values point to provider folders. The extracted source ZIP supplies the dependency folders itself, so
another machine only needs compatible pinned tool paths. Do not commit credentials or normal app settings.

This machine's implementation/rehearsal uses:

| Role | Location |
| --- | --- |
| Fast build workspace, source captures, cache and scratch | `D:/fr-release` |
| Machine bindings | `D:/fr-release/bindings.local.json` |
| Python environment | `D:/fr-release/venv` |
| Final review bundle | `E:/Dropbox/3D Printing/ParametricDesigns/.artifacts/output/filament-rack/filament_rack_release.zip` |

Windows active work must be on D:. Preflight requires at least 8 GiB free; allow substantially more for the full matrix.
Before large runs inspect available headroom and cold archive candidates; do not move existing evidence automatically.
The command sets its own TEMP/TMP and cache paths and uses a separate Bambu `--datadir` for each comparison job. Normal
user profiles and app data are not repointed. Completed bundles may be retained on E:. Artifact basenames remain stable;
the manifest version and versioned Pages path establish release scope. `--replace-local` explicitly replaces the current
review bundle, not a published version.

## Commands

PowerShell, using the configured local Python environment:

```powershell
$root = 'E:/Dropbox/3D Printing/Designs/20260926 Filament rack'
$python = 'D:/fr-release/venv/Scripts/python.exe'
$release = Join-Path $root 'tools/release.py'
$bindings = 'D:/fr-release/bindings.local.json'
$work = 'D:/fr-release'
$output = 'E:/Dropbox/3D Printing/ParametricDesigns/.artifacts/output/filament-rack'
$env:TEMP = "$work/tmp"
$env:TMP = $env:TEMP
$env:UV_CACHE_DIR = "$work/cache/uv"
$env:UV_PROJECT_ENVIRONMENT = "$work/venv"

# Install exactly the locked dependencies on D: when setting up the reference environment.
uv sync --project $root --locked --python 3.14.2

# No render or slice: resolve the source, pins and matrix, and report the intended output.
& $python -B $release plan --version v0.1.0-local --repository local/filament-rack `
    --source-ref working --preset recommended --bindings $bindings --work-root $work

# Small end-to-end build; change smoke to recommended for the complete local release.
& $python -B $release build --version v0.1.0-local --repository local/filament-rack `
    --source-ref working --preset smoke --bindings $bindings --work-root $work `
    --output-directory $output --workers 4 --replace-local

$bundle = Join-Path $output 'filament_rack_release.zip'
& $python -B $release verify --bundle $bundle
& $python -B $release preview --bundle $bundle --work-root $work --port 51467
```

`preview` prints a loopback-only URL and serves the extracted offline guide. Open that URL directly in the in-app or
ordinary browser; it does not launch an automated Chrome window. Stop the foreground server with Ctrl+C. Use
`--extract-only` to print the HTML path without starting a server. The offline guide's download links use included files.

For committed release inputs, replace `working` with the exact Git commit or tag. All selected release files must exist
at that ref and match the checkout; unrelated dirty files elsewhere in Personal Designs do not block a release.
Uncommitted implementation cannot be silently called a committed release: `working` is explicitly a local rehearsal,
identified by its full input digest. No command creates commits or tags for you.

After extracting `assets/filament_rack_source.zip`, run the same command with `--source-ref captured`. The capture verifies
every project input and uses its bundled libraries. Editing that capture requires an explicit working rehearsal or a
new commit. The original collection, registry, paths and Git history are not needed to rebuild a capture.

`lock --bindings <local-json> --work-root <D-path>` is an explicit maintenance command. Existing locks require
`--replace-lock`. It hashes the selected installations, libraries, profiles and vendored helpers without downloading
anything. Review the resulting change and repeat local validation. Ordinary builds cannot refresh their own lock.

## Estimates and print limitations

Each comparison uses the existing Bambu CLI slicer and checks its effective settings and G-code checksum. M1 uses one
nominal wall; Plain uses two. Both use 5% gyroid and the local PETG X1C process. Minimal and Fuller shell definitions
remain in the existing estimator, selected by the release definition. The build resolves X1 Carbon 0.4 mm, 0.20 mm Standard
and Bambu PETG Basic from the locked Studio installation, including inherited settings and script includes.
It generates baseline JSON and two XML templates in the local build cache under 'profiles/'.
The slicer checks the printer, process, material, temperatures, nozzle, bed, flow limit and requested overrides.
Keep the cache private. Only the generator and installed resource hashes belong in source control. Brim is explicitly off for these body comparisons.

The local release conservatively reserves the complete front 28 mm band with positive clearance, in addition to the
bed envelope. This uses the X1C profile's front exclusion extent as a conservative comparison reservation, not a measured
guarantee about runtime calibration. Some large base variants therefore have **placement unavailable** records under
this printer/profile. The release definition explicitly permits these nonnumeric records. Their STLs remain available
for other printer/layout choices; no mass/time is invented or borrowed from another configuration. A release reports
actual slices separately from unavailable cells. Set `allow_unavailable_estimates` false if every cell must be sliced.

Runtime calibration, startup clearance beyond the declared reservation, adhesion, real loaded material and physical
strength need a separate print preparation/review. No sliced printer jobs are distributed. Do not infer print readiness
from a successful geometry export, recorded estimate or passing package verification.

## Sealed output and reproducibility

`filament_rack_release.zip` contains:

- `assets/`: individual distributed STLs, complete kits, portable source, standalone verifier, offline guide ZIP
  and version-specific Pages ZIP.
- `offline/`: directly usable guide, relative images and local download links.
- `pages/`: root redirect and `versions/<version>/` with tag-specific GitHub download links. These prospective URLs
  are verified against the bundled asset inventory; no remote destination is contacted.
- `release_manifest.json` and `SHA256SUMS`: exact input identities, configurations, image/mesh/estimate associations,
  kit contents, sizes and hashes. Volatile machine paths and slicer job details stay in local cache receipts.

Run `assets/filament_rack_verify.py <bundle.zip>` with Python 3.11+ for stdlib-only verification, independent of the source
checkout, toolchain and registry. Verification checks the exact member list, safe paths, coverage, source capture,
image hashes, individual/kit geometry equality, parameter manifests, estimate associations and local/versioned links.
SHA-256 provides integrity, not authorship or authenticity.

Interrupted builds resume only from matching input digests and validated output hashes. An OS workspace lock prevents
two writers. Incomplete receipts are cache misses. Full-image, mesh and job results have distinct receipts; corrupted
bytes trigger recomputation. Source/dependency/tool pins are rechecked before sealing. Identical cache-backed builds
produce identical bundles; clean rebuild equivalence is measured separately. Fixed archive ordering/timestamps and
canonical JSON remove packaging noise, but platform rendering/mesh ordering and slicer behavior are not assumed to be
universally byte-identical.

The independent clean smoke rebuild on the pinned Windows reference environment reproduced all nine STL files and ten
PNG files byte for byte. Across its sixteen comparisons, Bambu's raw estimates differed by at most 0.000657 g and
2.204 seconds from the reference run. Preserve these actual values; do not round them in the manifest to claim clean
bundle byte equality. The selector's display precision is separate from retained raw results. Cache-backed packaging
repeatability and independently sliced numerical repeatability are different checks.

## Local publication rehearsal

```powershell
& $python -B $release publish-plan --bundle $bundle --repository local/filament-rack
& $python -B $release rehearse-publish --bundle $bundle --repository local/filament-rack `
    --store D:/fr-release/simulated-github --promote
```

The first command validates destination, version and asset limits. The second copies the exact sealed bytes to a local
stand-in, then advances upload -> release -> versioned Pages -> explicit landing-page promotion. It never rebuilds
geometry or recomputes estimates. Repository/bundle conflicts and altered existing assets are rejected. `--fail-at pages`
injects a failure after release completion to test retries while preserving the preceding landing page. Run without the
failure flag to resume. Older versions do not become the landing page without `--promote`.

## GitHub setup, once publication is authorized

The standalone repository is private. These steps apply only after publication is authorized.

1. Establish the standalone source checkout with this design at its repository root. Preserve one editable master and
   the design IDs when changing its library binding. Do not push the whole Personal Designs collection. Review the
   distribution terms in `release/ATTRIBUTION.md` before making it public.
2. Choose the public repository. Run the local command below to set the README's actual Pages link, then commit the
   project and its pinned inputs. The source ZIP includes the README and `.github/workflows/pages.yml`.
3. Push that source and workflow to the repository's default branch. In Settings -> Pages select GitHub Actions.
   Configure the `github-pages` environment with the desired reviewer/deployment rules. Use a token with Contents write
   for release uploads and Actions write for optional workflow dispatch. The workflow itself needs only Contents read,
   Pages write and OIDC write; it uses its own repository token.
4. Build from the exact source commit with the real repository name and release version. The publisher checks every
   captured project file against that commit's remote tree. Working rehearsals and collection-prefixed trees cannot
   masquerade as standalone source releases.

```powershell
# Local text edit only; run before committing and building for the selected repository.
& $python -B $release set-pages-link --repository OWNER/REPO
```

The default Pages URL is `https://OWNER.github.io/REPO/`; account-site repositories use the account root. For a custom
domain, edit the README link and configure the domain before building; the current publisher checks the default URL,
so custom-domain-only README links need a corresponding publisher change.

## Publish a reviewed bundle

```powershell
# Local inspection only: no credentials or remote requests.
& $python -B $release publish --bundle $bundle --repository OWNER/REPO

# Remote operation: run only after that repository, version and bundle have been approved.
$approvedSha256 = (Get-FileHash -LiteralPath $bundle -Algorithm SHA256).Hash.ToLower()
& $python -B $release publish --execute --bundle $bundle --repository OWNER/REPO `
    --sha256 $approvedSha256 --work-root D:/fr-release-publish `
    --deploy-pages --promote
```

Read the reviewed checksum from the review record when publishing from a different machine; do not treat computing a
new checksum as approval of changed bytes. `GH_TOKEN` or `GITHUB_TOKEN` supplies credentials; neither enters the bundle
or publication receipt. Use a separate publication work root for each repository/version/bundle. Its
`publication.json` records the last successful phase and workflow link.

The publisher verifies the existing public repository, source commit, README link and tag before writing. It creates
only a missing tag pointing at that exact commit, then creates or resumes a matching draft release. Existing assets
must match both inventory and downloaded bytes. It uploads only missing draft assets, verifies the complete set,
publishes the release and checks anonymous downloads before dispatching Pages. Public releases are never patched to
replace model files. A moved tag, changed asset or different bundle for the same version stops the operation.

Omit `--deploy-pages` to publish files without deploying the guide. Omit `--promote` to keep the current landing version.
The first Pages deployment requires promotion. Rerun the same command to resume an interrupted upload; verified files
are reused. If public downloads have not propagated yet, the release remains published and a rerun resumes from there.
An already requested Pages run is not automatically dispatched again. Use `--retry-pages` with `--deploy-pages` to request
another run from the same bundle after fixing a deployment failure. The CLI reports dispatch, not completed deployment;
the workflow's final check records actual completion in Actions.

## Pages deployment

`.github/workflows/pages.yml` has only `workflow_dispatch`, with tag, bundle SHA-256 and promotion inputs. It can be
started manually in Actions or dispatched by the publisher. It does not run on push, tag creation or release events.
Official actions are pinned to full commit hashes, and deployments are serialized without cancellation.

The workflow checks out the deployment tools, obtains the configured site URL, and runs `prepare-pages --execute`.
That command lists published Filament Rack releases, downloads their checksum-marked bundles anonymously, verifies
them, verifies every selected release download anonymously, and copies their exact versioned HTML/images into the site.
Thus manual dispatch cannot bypass the publisher's public-download checks. It preserves the current landing version unless
promotion was requested. Previously deployed versions must still exist with the same checksums. No models are rendered
and no estimates are recomputed. The Pages artifact contains only the site; STL/ZIP downloads stay in Releases.

After `upload-pages-artifact` and `deploy-pages`, `check-pages` waits for the deployed root, release index and selected
version page to match the prepared bytes. Preparation failure prevents deployment. A failed deployment leaves Releases
intact and can be retried. A propagation-check failure marks the run failed; inspect Actions before retrying because
the deployment itself may already have completed. Previous version URLs remain available; promoting an older release
is explicit. The landing-page index is `releases.json`, generated during deployment, not by browser-side API polling.

## Verification commands

```powershell
& $python -B -m unittest discover -s "$root/tests" -p 'test_release*.py' -v
& $python -B "$root/tests/test_release_browser.py" --bundle $bundle `
    --browser 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' `
    --work-root D:/fr-release/browser-check --report D:/fr-release/browser-check/report.json
```

Tests cover cache corruption/input changes/interruption, workspace concurrency, deterministic archives, missing cells,
kit/individual differences, source and link coverage, version mismatch, publication blocking, and local Pages-failure
recovery. End-to-end rehearsal uses real OpenSCAD and Bambu, not fixture values. Review the generated selector, mobile
layout, calculated parts lists, profile totals, labels, image enlargement and local downloads when changing UI or matrix semantics.
The opt-in browser command uses an isolated headless profile on D: for interaction verification and exact desktop/mobile
viewport screenshots. It does not modify ordinary browser settings or suppress automation warnings. Its pinned
`websocket-client` development dependency supplies the standard DevTools protocol connection used for viewport capture.
Publisher tests use an in-memory GitHub service and mocked HTTP boundaries: they never create repositories, upload to
GitHub or dispatch Actions. Run `actionlint .github/workflows/pages.yml` for workflow context/schema checks; the local
validation used checksum-verified actionlint 1.7.12. PyYAML is a locked development dependency for trigger/action tests.
