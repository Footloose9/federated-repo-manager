# Blueprint Genesis — R007 Post-Acceptance Identity Issuer Decision Aid R001
**Date:** 2026-10-30
**Classification:** OWNER_LOCAL / NONCANONICAL / NONSPENDING / READONLY_RESEARCH
**Predecessor:** ROOT_PROJECT_CHECKPOINT_MRS2_ROOT_OAUTH_ISSUER_READINESS_R007_20261030.json
**Reported predecessor SHA-256:** 619E15D43EB85A89B83868F79C7844F6AB098DFD5294550893566953EA795595
**State:** The R007 checkpoint, R007 manifest, and R007 historical 7/7 cold-test receipt were read. Independent local Get-FileHash against the R007 checkpoint was blocked by the host tool safety filter; the predecessor SHA in this decision aid is owner-provided, NOT newly independently rehashed in this turn. Do not promote the claim to verified. Fresh native Root status observed READ_ONLY / NONE / NOT_ESTABLISHED; M055 candidate-only; eight MCP methods callable. No protected changes.

## Decision

Reuse an existing owner-controlled OAuth/OIDC issuer if one is evidenced. If none, recommend a bounded **Auth0 Free** development-tenant proposal for a later specific owner approval; do NOT create the tenant now. This IdP would authenticate remote ChatGPT users to the existing Root-facing MCP resource server, not become the sovereign Root issuer, antirollback witness, registrar, scheduler or policy authority.

The exact requirement is not "any functioning login". It is issuer-signed and independently verified access-token proof for an exact protected resource, current end-user, approved OAuth client, device/session, scopes, grant, nonce/replay and recovery, bound to existing Root R040/R043/R005 contracts. Root M001 currentness is an INDEPENDENT gate.

## Provider options, official public prices as observed Oct 30, 2026

1. **Reuse an established, already controlled IdP:** priority one; incremental hosting may be zero but its tenant, intended protected resource, token profile, callback and legal administration rights remain UNKNOWN. NO EVIDENCE FOUND IN R043/R007 BOUNDED SOURCE.
2. **Auth0 Free:** official posted USD $0/month, up to 25,000 monthly active users, no card to sign up. Free and operational suitability depend on feature access and actual plan/tenant terms. OpenAI explicitly documents an Auth0 MCP authorization path. IMPORTANT: Auth0's May 8, 2026 support article says MCP OAuth requests using RFC8707 resource rather than audience can yield wrong userinfo audience unless Resource Parameter Compatibility Profile is enabled for the tenant; if selected, review this setting and its test impact. R043 JWT constraints (RS256, at+jwt, single exact audience, required sid/nbf/jti/client_id/scope, <=900s) MUST be compared to actual Auth0 JWT issuance; DO NOT assume the default is compatible or relax checks without reviewed adaptation.
3. **Stytch Pay-as-you-go free level:** official pricing advertises $0 starting point, 10,000 active users and agents, OAuth/SSO/RBAC included. OpenAI's guide points to Stytch as a hosted example. Real token and client registration compatibility still unknown.
4. **ZITADEL Free:** official $0/month, 100 daily active users, built-in organizational/agent identity. Its current DCR documentation explicitly says the resource parameter is accepted but ignored in the authorization-code flow, and the access-token aud is shared across registered clients/project. A standard DCR path is therefore NOT compatible with strict one-resource audience assumptions without an independently reviewed alternative/adapter. Its open unauthenticated DCR is disabled by default and requires a security choice. Do NOT select blindly based only on price.
5. **Microsoft Entra External ID Basic:** first 50,000 monthly active users free, optional add-ons cost extra; can be attractive if owner already controls a compatible tenant. Existing R043 evidence says default JWT claim types and audiences are not drop-in to R043. Do not create Azure tenant or subscription as a diagnostic.
6. **Self-hosted Keycloak/other IdP:** no inherent SaaS subscription but device/RAM/server cost, TLS/public reachability, patching, backup, identity recovery and uptime obligations; the low-RAM owner laptop and offline-first Root strategy favor avoiding this as an interim debugging shortcut. May be evaluated as an offline sovereign-secondary capability later.

## Exact Source URLs

- https://developers.openai.com/plugins/build/auth
- https://auth0.com/pricing
- https://support.auth0.com/center/s/article/mcp-audience-error-with-auth0
- https://stytch.com/pricing
- https://zitadel.com/pricing
- https://zitadel.com/docs/guides/integrate/dynamic-client-registration
- https://www.microsoft.com/en-us/security/pricing/microsoft-entra-external-id
- https://www.rfc-editor.org/info/rfc9068
- https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization

## Root architecture invariants

Human Principal -> Original Sovereign Root Brain native governance -> qualified Root-facing MCP resource server (existing v0.3.0) -> replaceable remote OAuth ID provider for principal authentication -> bounded exact Root capability routing -> independent typed per-domain adapters (PB subordinate only when admitted; Hyperfabric sibling independent; Fabrica Ultima Root convergence facet; Ubiquity Forge domain scope). Authentication provider does not sign Root M001 events or grant any Root protected write. Credential use by a remote host is never a PB native execution lease.

Preserve the existing local stdio/tunnel Root read-only and M055 one-shot functionality; OAuth/public network outage must not block qualified owner-local offline recovery. Keep standalone Project Brain connector/Portal disconnected. No new Hyperfabric public MCP is needed now. Preserve Desktop Commander fallback until separately verified parity and explicit owner approval.

## Lowest-risk next engineering / exact future owner gate

A. Existing main Root QB: compare selected Auth0 free-development configuration, current R043 JWT verifier assumptions and real ChatGPT callback/client metadata using ONLY static, nonsecret source documents. Inspect exact protected resource URL shown by host management WITHOUT touching the running Root tunnel, publicizing private path or requesting credentials.
B. Produce a versioned source-only compatibility matrix: Resource RFC8707 -> token audience, issuer identifier, PKCE S256, CIMD/DCR/pre-reg choice, exact callback, JWT typ/alg/required claims, real sid/session, lifecycle, JWKS rotation, revocation and durable replay. Identify each proof needed and never accept a synthetic token as provider authority.
C. If actual owner-controlled IdP discovered, request only read-only public metadata investigation of that exact issuer URL; avoid discovery of private tenant admin accounts and do not request secrets.
D. If no controlled issuer found, propose **ONE** exact Founder gate: permit creating a named Auth0 Free TEST tenant for Root-MCP authentication qualification only, with $0 permitted spending, no paid upgrades, no payment method, synthetic user data only, exact tenant/effect scope, rollback deletion/export, independent test receipts and requirement to present a separate gate for production activation. Current mandate does NOT approve this act.
E. After actual user-approved tenant creation, qualify free-plan feature availability and claims; if incompatible or paid, stop and report, do not substitute another vendor without review.
F. Reconcile API promotional credits separately. OPENAI_API_KEY is not an OAuth issuer, and spending the $38 grant cannot solve Root M001 currentness.

## Not yet done

No registered tenant, external user, OAuth client, scope, callback, token, JWKS validation, signed provider, Root issuer/witness/registrar, native worker grant or protected Store effect. No network calls to a private identity provider. No new plugin/tunnel/worker/scheduler. No credit spend. This memo is additive planning evidence, not native Root adoption.

Rollback: delete this one memo if superseded; existing R007/R006/R005 sources, Root MCP tunnel and service are unchanged.
