# eso-openbao-auth

Dépôt de travail pour l'authentification de l'External Secrets Operator (ESO) vers
OpenBao à partir de l'identité Kubernetes de son vcluster, via OIDC/JWKS.

## Contenu

- `openspec/` — planning OpenSpec (change `eso-openbao-k8s-auth`).
  - `changes/eso-openbao-k8s-auth/` : `proposal.md`, `specs/`, `design.md`, `tasks.md`.
  - `changes/eso-openbao-k8s-auth/diagrams/` : diagramme d'architecture (HTML autonome + source JSON).
- `vcluster/` — livrables vcluster (v0.35).
  - `eso-values.yaml` : patch des values (issuer OIDC + SAN).
  - `README.md` : URL JWKS, claims et usages OpenBao/ESO.
- `openbao/` — configuration OpenBao via Crossplane `provider-vault` (MR namespaced).
  - `README.md` : provider, ProviderConfig, token, application, vérification.
  - `*.yaml` : `ProviderConfig`, `AuthBackend` JWT, policies et rôles read/write.
- `eso/` — exemples ESO dans le cluster ESO, répartis sur deux namespaces.
  - `read/` (ns `eso-read`) : namespace, SA `eso-openbao-auth`, `SecretStore read`
    (rôle `eso-openbao-read`), `ExternalSecret` (pull `eso/*`).
  - `write/` (ns `eso-write`) : namespace, SA `eso-openbao-auth`, `SecretStore write`
    (rôle `eso-openbao-write`), `PushSecret` (push `eso-push/*`).

## Principe

Les deux clusters exposent déjà leur API k8s via un ingress public. On réutilise
l'ingress du vcluster ESO pour servir l'OIDC/JWKS, et OpenBao valide les jetons ESO par
signature JWKS (pas de `TokenReview` cross-cluster, pas de credential statique).

## OpenSpec

```bash
openspec validate eso-openbao-k8s-auth --strict
openspec status --change eso-openbao-k8s-auth
```

Le déploiement/manifestes ne sont pas encore réalisés : voir `openspec/changes/eso-openbao-k8s-auth/tasks.md`.

## Documentation (MkDocs)

Les artefacts OpenSpec sont publiés via MkDocs Material sur GitHub Pages :
https://oblinp.github.io/Openbao/ (workflow `.github/workflows/docs.yml`).

Le dossier `docs/` est généré (non versionné) à partir des artefacts par
`scripts/gen_docs.py`.

```bash
pip install -r requirements-docs.txt
python scripts/gen_docs.py
mkdocs serve          # prévisualisation locale
# ou
mkdocs build          # génère site/
```

Prérequis une seule fois côté dépôt : Settings → Pages → Source = **GitHub Actions**.
