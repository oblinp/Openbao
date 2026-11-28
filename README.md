# eso-openbao-auth

Dépôt de travail pour l'authentification de l'External Secrets Operator (ESO) vers
OpenBao à partir de l'identité Kubernetes de son vcluster, via OIDC/JWKS.

## Contenu

- `openspec/` — planning OpenSpec (change `eso-openbao-k8s-auth`).
  - `changes/eso-openbao-k8s-auth/` : `proposal.md`, `specs/`, `design.md`, `tasks.md`.
- `vcluster/` — livrables vcluster (v0.35).
  - `eso-values.yaml` : patch des values (issuer OIDC + SAN).
  - `README.md` : URL JWKS, claims et usages OpenBao/ESO.
- `eso/` — exemples ESO dans le cluster ESO.
  - `openbao-ca-configmap.yaml` : CA d'OpenBao (TLS passthrough) pour `caProvider`.
  - `secretstore-openbao.yaml` : `SecretStore` read (rôle `eso-openbao-read`).
  - `secretstore-openbao-push.yaml` : `SecretStore` write (rôle `eso-openbao-write`).
  - `externalsecret-openbao.yaml` : `ExternalSecret` (pull `eso/*`, Store read).
  - `pushsecret-openbao.yaml` : `PushSecret` (push `eso-push/*`, Store write).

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
