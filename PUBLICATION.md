# RouteLab publication checklist

Stage 8 prepares a local learning project. No license for original work has
been chosen. The source is on GitHub. The application runs locally.

## Before a public source release

1. Review `git status --short --ignored` and `git ls-files -co --exclude-standard`.
   Before committing, review `git diff --cached --stat` and the staged content
   locally. Scan staged files and every branch/tag for secrets before a push.
   Rotate any exposed key at its issuer. Adding an ignore rule does not remove
   tracked files or previous commits. Never include real addresses, exported
   rides, screenshots with personal information or private checkpoint folders.
2. The stage review found no tracked files or commits. The current local key
   did not match the candidate files or production output. This is a snapshot,
   not a guarantee for subsequent changes. Keep the root .env owner-readable
   only. Keep .env.example blank. Variables prefixed VITE_ are public.
3. Keep the demo synthetic. Do not replace it with personal route responses.
   Review frontend/src/parameters.json for aggregate-only results after each
   refresh. Confirm storage and reuse conditions for live services.
4. Keep the derived Massachusetts polygon archive local. No explicit
   redistribution grant for the [LMEC prepared file](https://github.com/nblmc/massachusetts-municipal-boundaries)
   was identified in this review. Confirm upstream permissions before bundling
   data. [DEVELOPMENT.md](DEVELOPMENT.md) explains optional preparation. Without polygons routes
   still load and the live town list is unavailable.
5. Review the licenses below and select terms for original work only. Repeat
   dependency advisory and license checks against the final lockfiles before
   release. Stage 8 checked installed packages and consistency, not every
   upstream advisory. Use a clean install and run all README checks.

## Software and credit

For the author's own code, consider [MIT](https://choosealicense.com/licenses/mit/)
for straightforward reuse with attribution. This is a recommendation, not
a grant. No LICENSE was added. The npm project is private and the default
scaffold declaration was removed. Third-party terms remain separate.

- React and React DOM, KaTeX, Vite and Tailwind CSS use MIT terms. Leaflet
  uses BSD-2-Clause. Lucide includes ISC and upstream icon notices. Inter
  and Manrope use the SIL Open Font License 1.1. Preserve copyright and license
  notices with distributed assets, including fonts.
- [React Leaflet and its core](https://github.com/PaulLeCam/react-leaflet/blob/master/LICENSE.md)
  use Hippocratic 2.1 with notice and human-rights conditions. Review these
  conditions for the intended use and recipients before distribution. Do not
  describe the whole bundle as MIT. The npm postbuild step copies installed
  runtime notices to dist/THIRD-PARTY-NOTICES.txt. Ship that file with builds.
  Review the notice list if dependencies or bundled assets change.
- The Python pins are in backend/requirements.txt. FastAPI and Pydantic use
  MIT, Uvicorn and Starlette BSD-3-Clause, Requests Apache-2.0 and certifi
  MPL-2.0. Preserve third-party licenses and applicable notices when shipping
  environments or containers. Review any modifications to covered files.
- Routing and geocoding use [HeiGIT](https://account.heigit.org/info/tos).
  Check the [plan](https://account.heigit.org/info/plans) for permitted use,
  attribution, quotas, storage and caching. Use the provider's required
  wording in maps and downloads. RouteLab credits openrouteservice.org
  and [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
  on maps and in GPX metadata. Check ODbL database obligations separately
  before sharing derived datasets. Respect the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
  including visible credit, normal HTTP caching and no bulk downloads.
  Select a provider suited to expected traffic before hosting.
- External [Google Maps links](https://developers.google.com/maps/documentation/urls/get-started)
  transmit coordinates when opened. They do not reproduce the ORS route
  exactly. Do not promise navigability, access, measured traffic or safety.

## Before any public service

**High priority.** The existing worker trusts a single local user. It binds to
loopback and restricts browser origins. CORS is not authentication. A job UUID
is not an ownership check. Keep the developer servers and credentialed API
private. Add authentication and per-user job authorization, enforce body,
submission, concurrency and spend limits before accepting work, and protect
every chargeable endpoint. Use HTTPS, explicit trusted hosts and origins,
appropriate CSRF protection, server-only secret management and rotation.
See the [OWASP REST checklist](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).

**Reliability and privacy.** The queue, quota windows and 32 retained jobs
are in one process. A restart loses them. Separate workers and CLIs do not
share limits. Introduce central accounting and coordinated job ownership
before scaling. Set job expiry, deadlines, bounded queues and recovery for
lost submissions. Redact coordinates, addresses, job IDs and authorization
headers from logs. Document third-party data transfers, retention, removal
and the privacy implications of local favorites. Assess content security
policy, backups, alerting, dependency updates and incident handling.

**Hosting options.** A static demo could serve a reviewed build with a fixed
mock client, no API and licensed tiles. The current root defaults to live
mode, so a query string alone does not isolate the demo. A live service could
serve static assets and proxy a protected API on one origin, with routing
workers behind that gateway. A separate static host and API require explicit
origins and the same protections. GitHub Pages alone cannot run FastAPI or
protect an ORS key. None of these configurations has been deployed.
