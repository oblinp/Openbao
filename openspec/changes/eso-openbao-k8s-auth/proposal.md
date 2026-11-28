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
- Configurer OpenBao de façon déclarative via **Crossplane provider-vault** (MR namespaced
  `*.vault.m.upbound.io`) : activer l'auth **JWT/OIDC** et créer **deux rôles distincts**
  bornés à l'`iss`, à l'`aud` et au `sub` du ServiceAccount de chaque namespace, un rôle
  read (policy lecture du pull) et un rôle write (policy écriture du push, préfixe distinct).
- Fournir **deux `SecretStore`** ESO dans **deux namespaces** (`eso-read` et `eso-write`),
  chacun avec son SA `eso-openbao-auth` local : `openbao` (read) pour le pull et
  `openbao-push` (write) pour le push, avec un `ExternalSecret` et un `PushSecret` d'exemple.
- **Pas** de `TokenReview` cross-cluster, **pas** de `system:auth-delegator`, **pas** de
  jeton reviewer longue durée.
- Faire confiance à la CA custom du proxy du vcluster ESO côté OpenBao
  (`oidc_discovery_ca_pem`/`jwks_ca_pem`). Côté ESO, OpenBao est exposé sur une ingress
  dédiée avec un certificat valide : **aucune CA custom nécessaire**.

## Capabilities

### New Capabilities
- `secrets/eso-openbao-auth`: comportement d'authentification d'ESO vers OpenBao à partir
  de l'identité Kubernetes (émission/validation de jeton via JWKS, liaison `iss`/`aud`/`sub`),
  et périmètre d'accès KV séparé en une policy read (pull) et une policy write (push),
  via l'ingress public existant de l'API.

### Modified Capabilities
<!-- Aucune : le projet n'a pas encore de specs existantes. -->

## Impact

- **vcluster ESO** (v0.35) : `controlPlane.distro.k8s.apiServer.extraArgs` (issuer aligné
  sur le host public), `controlPlane.proxy.extraSANs` ; réutilisation de l'ingress public
  existant de l'API k8s (pas de nouvel Ingress).
- **OpenBao** : configuration déclarative via **Crossplane provider-vault** (MR namespaced
  `*.vault.m.upbound.io`) : `AuthBackend` JWT, policies `eso-openbao-read` /
  `eso-openbao-write` et rôles read/write (`boundClaims` avec `iss` + `sub` par namespace).
- **ESO** : namespaces `eso-read` et `eso-write`, chacun avec un SA `eso-openbao-auth` et
  un `SecretStore` (read `openbao` / write `openbao-push`), `ExternalSecret` (ns
  `eso-read`) + `PushSecret` (ns `eso-write`) d'exemple ; rôles OpenBao liés au `sub` de
  chaque namespace.
- **Réseau / TLS** : egress OpenBao → host public de l'API du vcluster ESO (CA custom) ;
  egress ESO → OpenBao (ingress dédiée, certificat valide / CA publique).
- **Sécurité** : les deux API k8s sont déjà publiques ; on s'appuie sur l'authentification
  native de l'API pour les autres chemins ; pas de credential statique inter-cluster.
