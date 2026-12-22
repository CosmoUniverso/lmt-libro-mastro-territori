# Sicurezza della release v0.11.0

Consultare `docs/SECURITY.md` e `docs/MULTI_CONGREGATION.md`.

La release separa database, credenziali, filesystem, sessioni, token e audit per congregazione. `SECRET_KEY`, `TENANT_CREDENTIAL_KEY`, `POSTGRES_PASSWORD`, token e backup sono segreti e non devono essere committati o inviati senza cifratura.

Stato: PILOT_CANDIDATE. PostgreSQL reale, Docker/Caddy, ripristino completo, dispositivi mobili, antivirus, penetration test e SBOM non sono ancora verificati nell’ambiente di sviluppo.
