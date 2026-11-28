# Proposal : authentification ESO → OpenBao via identité Kubernetes (JWKS)

## Why

L'External Secrets Operator (ESO) tourne dans un vcluster distinct du vcluster qui
héberge OpenBao. Aujourd'hui aucune méthode ne permet à ESO de prouver son identité
Kubernetes à OpenBao sans partager un credential statique (token, AppRole) entre les
deux clusters. On veut qu'ESO s'authentifie sur OpenBao grâce au jeton ServiceAccount
de son vcluster, sans secret applicatif longue durée, même quand les deux clusters ne
partagent pas leur API server.

## What Changes

- Publier l'identité K8s du vcluster ESO (vcluster v0.35) via l'endpoint **OIDC/JWKS**
  déjà servi par l'ingress public de son API k8s (`/.well-known/openid-configuration` et
  `/openid/v1/jwks`), en alignant `--service-account-issuer` sur le host public existant.
- Activer l'auth **JWT/OIDC** d'OpenBao et créer un rôle borné à l'`iss`, à l'`aud` et au
  `sub` du ServiceAccount ESO, avec une policy least-privilege sur le KV (lecture d'un
  préfixe de pull, écriture d'un préfixe de push distinct).
- Fournir un `SecretStore` ESO (provider vault, `auth.jwt` +
  `kubernetesServiceAccountToken`) ciblant OpenBao, avec un `ExternalSecret` (pull) et un
  `PushSecret` (push) d'exemple.
- **Pas** de `TokenReview` cross-cluster, **pas** de `system:auth-delegator`, **pas** de
  jeton reviewer longue durée.

## Capabilities

### New Capabilities
- `secrets/eso-openbao-auth`: comportement d'authentification d'ESO vers OpenBao à partir
  de l'identité Kubernetes (émission/validation de jeton via JWKS, liaison `iss`/`aud`/`sub`),
  et périmètre d'accès KV pull (lecture) / push (écriture sur préfixe dédié), via l'ingress
  public existant de l'API.

### Modified Capabilities
<!-- Aucune : le projet n'a pas encore de specs existantes. -->

## Impact

- **vcluster ESO** (v0.35) : `controlPlane.distro.k8s.apiServer.extraArgs` (issuer aligné
  sur le host public), `controlPlane.proxy.extraSANs` ; réutilisation de l'ingress public
  existant de l'API k8s (pas de nouvel Ingress).
- **OpenBao** : méthode `auth/jwt` (config discovery ou `jwks_url`), policy
  `eso-openbao-kv` (read `secret/eso/*` + write `secret/eso-push/*`), rôle `eso-openbao`.
- **ESO** : `SecretStore` namespaced `openbao` (provider vault, `auth.jwt`),
  `ExternalSecret` + `PushSecret` d'exemple, ServiceAccount
  `external-secrets/eso-openbao-auth`.
- **Réseau** : egress OpenBao → host public de l'API du vcluster ESO ; egress ESO →
  OpenBao public.
- **Sécurité** : les deux API k8s sont déjà publiques ; on s'appuie sur l'authentification
  native de l'API pour les autres chemins ; pas de credential statique inter-cluster.
