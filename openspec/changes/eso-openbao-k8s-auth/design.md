# Design

## Context

- Un cluster hôte GKE porte deux vclusters **v0.35** : l'un héberge OpenBao (vcluster A),
  l'autre ESO (vcluster B). Les deux vclusters ont des API servers **distincts** et ne
  partagent pas leur plan de contrôle ; OpenBao est joint par ESO sur un host public
  (`https://<openbao-host>`).
- **Les deux API k8s sont déjà exposées via ingress public.** On réutilise l'ingress public
  existant de l'API du vcluster B pour servir l'OIDC/JWKS : aucun nouvel Ingress n'est
  nécessaire, il faut seulement que l'`iss` des jetons corresponde au host public existant.
- Les jetons ServiceAccount d'ESO sont émis par l'API server du vcluster B. Faire un
  `TokenReview` cross-cluster obligerait à maintenir un jeton reviewer longue durée avec
  `system:auth-delegator` côté B — inutile ici.
- ESO doit couvrir deux flux : **pull** (`ExternalSecret`, lecture sous `eso/*`) et
  **push** (`PushSecret`, écriture sous un préfixe distinct `eso-push/*`). Les droits
  read et write d'OpenBao sont **strictement séparés** (policy et rôle distincts).
- Les ressources ESO sont réparties sur **deux namespaces** dans le vcluster ESO :
  `eso-read` (pull) et `eso-write` (push), chacun avec son SA `eso-openbao-auth` et son
  `SecretStore`. Le contrôleur ESO reste dans `external-secrets`.
- La configuration OpenBao (auth JWT, policies, rôles) est déclarative via **Crossplane
  provider-vault** (MR namespaced `*.vault.m.upbound.io`) ; manifests dans `openbao/`.
- **Les API k8s utilisent une CA custom** (ingress des vclusters en TLS passthrough) : le
  certificat présenté par le vcluster ESO est signé par cette CA custom, qu'OpenBao doit
  connaître pour valider le JWKS. **OpenBao est exposé sur une ingress dédiée avec un
  certificat valide** (CA publique) : aucune CA custom n'est nécessaire côté ESO.
- Voir `proposal.md` pour la motivation et `specs/secrets/eso-openbao-auth/spec.md` pour
  les exigences. Hypothèses retenues : KV v2 sur le mount `secret`, préfixes `eso/` (pull)
  et `eso-push/` (push), CA custom pour l'API k8s (OpenBao en CA publique). Hosts placeholders : `<eso-api-host>`
  (API publique du vcluster ESO, p. ex. `eso.k8s.example.net`) et `<openbao-host>`
  (OpenBao, p. ex. `openbao.example.net`).

## Goals / Non-Goals

**Goals:**
- ESO s'authentifie sur OpenBao via la signature JWKS du vcluster B, sans credential
  statique inter-cluster ni `TokenReview`.
- Réutiliser l'ingress public existant de l'API du vcluster B pour l'OIDC/JWKS.
- Séparer strictement les droits : policy/rôle read pour le pull, policy/rôle write pour
  le push, un `SecretStore` par flux et **un SA/namespace par flux**.
- Faire confiance à la CA custom de l'API k8s côté OpenBao (côté ESO, OpenBao a un certificat valide).

**Non-Goals:**
- Créer un nouvel Ingress ou modifier l'architecture d'exposition des API.
- Fédérer d'autres consommateurs (un rôle read + un rôle write, un SA par namespace).
- Automatiser la rotation des clés de signature du vcluster (gérée par vcluster).

## Decisions

### 1. Auth JWT/OIDC + JWKS plutôt que `auth/kubernetes` (TokenReview)
OpenBao valide la signature des jetons SA avec les clés publiques exposées par le vcluster
B. Aucun appel `TokenReview`, aucun `auth-delegator`, aucun jeton reviewer. Alternative
écartée : `auth/kubernetes` cross-cluster (exige un jeton reviewer longue durée, alors que
les API sont déjà publiques mais pas conçues pour un reviewer cross-cluster).

### 2. Émetteur aligné sur le host public existant
Le claim `iss` doit être le host public de l'API du vcluster B (déjà exposé) et égal au
`bound_issuer` d'OpenBao. On le fixe via `controlPlane.distro.k8s.apiServer.extraArgs` et
on ajoute ce host aux SAN du proxy. Si l'émetteur actuel est déjà ce host, l'`extraArgs`
est un no-op. Alternative écartée : laisser l'émetteur interne du vcluster (non joignable
depuis OpenBao).

### 3. Réutiliser l'ingress public existant en TLS passthrough
Les endpoints `/.well-known/openid-configuration` et `/openid/v1/jwks` sont servis par
l'API du vcluster B, donc déjà routés par l'ingress public existant (TLS passthrough). Le
passthrough transmet tous les chemins ; les chemins autres que découverte/JWKS restent
protégés par l'authentification native de l'API. Conséquence : le certificat présenté est
celui du proxy vcluster (CA interne), d'où la décision 8. Alternative écartée : Ingress
JWKS-only dédié (le passthrough ne filtre pas par chemin).

### 4. OpenBao configuré par découverte OIDC
`auth/jwt/config` utilise `oidc_discovery_url` (qui pointe vers le JSON de découverte, donc
`jwks_uri`), avec `oidc_discovery_ca_pem` pour faire confiance au certificat du proxy
vcluster. Variante supportée : `jwks_url` + `jwks_ca_pem` + `bound_issuer` explicites si la
découverte n'est pas fiable.

### 5. Policies et rôles read/write séparés, liés à un SA par namespace
Deux policies distinctes :
- `eso-openbao-read` : read `secret/data/eso/*`, read+list `secret/metadata/eso/*`.
- `eso-openbao-write` : create+read+update `secret/data/eso-push/*`,
  create+read+update+list `secret/metadata/eso-push/*`.

Deux rôles distincts, avec des `bound_claims.sub` différents :
- `eso-openbao-read` lié à `system:serviceaccount:eso-read:eso-openbao-auth` ;
- `eso-openbao-write` lié à `system:serviceaccount:eso-write:eso-openbao-auth`.

Les deux partagent `iss`/`aud` mais pas le `sub` : un jeton de `eso-read` est refusé par
le rôle write (et inversement). Un token read ne peut pas écrire ; un token write ne peut
pas lire le préfixe de pull.

### 6. ESO via `provider.vault.auth.jwt.kubernetesServiceAccountToken`
ESO demande un jeton projeté court (audience `openbao`) à l'API de son propre vcluster et
le présente à OpenBao. Alternative écartée : `auth.kubernetes` (nécessite TokenReview) et
`tokenSecretRef`/AppRole (credential statique).

### 7. Deux `SecretStore` dans deux namespaces
Les exemples (`eso/`) utilisent deux namespaces et deux Stores :
- `eso-read` : SA `eso-openbao-auth` + `SecretStore openbao` (rôle `eso-openbao-read`)
  + `ExternalSecret` ;
- `eso-write` : SA `eso-openbao-auth` + `SecretStore openbao-push` (rôle
  `eso-openbao-write`) + `PushSecret`.

Chaque Store référence le SA de son propre namespace ; le `sub` du jeton diffère donc par
flux. Le contrôleur ESO (namespace `external-secrets`) doit pouvoir créer un jeton pour les
SAs de `eso-read` et `eso-write` (`serviceaccounts/token`).

### 8. Confiance TLS : CA custom de l'API k8s côté OpenBao uniquement
- **OpenBao → vcluster ESO** : OpenBao fait confiance à la CA custom qui signe le
  certificat du proxy du vcluster B, via `oidc_discovery_ca_pem` (ou `jwks_ca_pem` en
  variante). La CA s'extrait de la chaîne présentée sur `<eso-api-host>`.
- **ESO → OpenBao** : OpenBao est exposé sur une ingress dédiée avec un certificat valide
  (CA publique) ; aucun `caProvider`/`caBundle` n'est nécessaire.
Alternative écartée : `tlsSkipVerify`/insecure (désactive la vérification).

### 9. Configuration OpenBao déclarative via Crossplane provider-vault (MR namespaced)
Les policies, l'auth JWT et les rôles sont des **Managed Resources namespaced** du
provider-vault Upbound (`*.vault.m.upbound.io`, `ProviderConfig` namespaced), appliqués
dans le namespace `openbao-config`. Le token du provider (bootstrap) est un Secret non
versionné ; il ne remplace pas l'identité ESO (validée par JWKS). Alternative écartée :
scripts `bao write` impératifs (pas de réconciliation/drift GitOps).

## Configuration de référence

### vcluster B (ESO) — values (v0.35)

```yaml
# Patch à fusionner avec les values existantes : ne pas écraser l'exposition de l'API.
controlPlane:
  distro:
    k8s:
      apiServer:
        extraArgs:
          # doit correspondre exactement au host public existant (ingress)
          - --service-account-issuer=https://<eso-api-host>
          - --api-audiences=https://<eso-api-host>,openbao
  proxy:
    extraSANs:
      - <eso-api-host>
# Aucun controlPlane.ingress/service ici : l'ingress public existant est conservé.
```

Le host public existant (`<eso-api-host>`) doit déjà pointer vers le Service du control
plane du vcluster B (nom de release ; confirmé dans le chart : `metadata.name: {{
.Release.Name }}`). Rien à créer côté ingress.

### OpenBao (vcluster A) — Crossplane provider-vault

La configuration est déclarative, gérée par **Crossplane `provider-vault`** (Upbound
v4.1.1) avec des **MR namespaced** (`*.vault.m.upbound.io`, ProviderConfig namespaced).
Les manifests complets sont dans `openbao/` :

- `ProviderConfig` (token de bootstrap dans un Secret non versionné) ;
- `AuthBackend` (`type: jwt`, `path: jwt`, `jwksUrl`, `jwksCaPem`, `boundIssuer`) ;
- `Policy` x2 (read/write) ;
- `AuthBackendRole` x2 (`boundClaims` avec `iss` + `sub`, `boundAudiences`, policies).

Extrait (rôle read) :

```yaml
apiVersion: jwt.vault.m.upbound.io/v1alpha1
kind: AuthBackendRole
metadata: { name: eso-openbao-read, namespace: openbao-config }
spec:
  forProvider:
    backendRef: { name: jwt }
    roleName: eso-openbao-read
    roleType: jwt
    userClaim: sub
    boundAudiences: [openbao]
    boundClaims:
      iss: https://<eso-api-host>
      sub: system:serviceaccount:eso-read:eso-openbao-auth
    tokenPolicies: [eso-openbao-read]
    tokenTtl: 3600
  providerConfigRef: { name: openbao, kind: ProviderConfig }
```

L'`AuthBackend` porte `jwksUrl`, `jwksCaPem` (CA custom du proxy vcluster ESO) et
`boundIssuer`. Vérification (lecture) :

```bash
kubectl -n openbao-config get providerconfig,authbackend,authbackendrole,policy
bao read auth/jwt/config
bao read auth/jwt/role/eso-openbao-read
bao read auth/jwt/role/eso-openbao-write
bao policy read eso-openbao-read
```

### ESO (vcluster B) — exemples

Fichiers complets dans `eso/read/` et `eso/write/`.

```yaml
# eso-read — Store READ (pull)
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao, namespace: eso-read }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      auth:
        jwt:
          path: jwt
          role: eso-openbao-read
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth }
            audiences: [openbao]
            expirationSeconds: 600
---
# eso-write — Store WRITE (push)
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao-push, namespace: eso-write }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      auth:
        jwt:
          path: jwt
          role: eso-openbao-write
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth }
            audiences: [openbao]
            expirationSeconds: 600
```

```yaml
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata: { name: app-from-openbao, namespace: eso-read }
spec:
  refreshInterval: 1h
  secretStoreRef: { kind: SecretStore, name: openbao }   # Store read
  target: { name: app-from-openbao, creationPolicy: Owner }
  data:
    - { secretKey: username, remoteRef: { key: eso/app, property: username } }
    - { secretKey: password, remoteRef: { key: eso/app, property: password } }
```

```yaml
apiVersion: external-secrets.io/v1alpha1
kind: PushSecret
metadata: { name: app-to-openbao, namespace: eso-write }
spec:
  refreshInterval: 1h
  secretStoreRefs:
    - { kind: SecretStore, name: openbao-push }          # Store write
  selector: { secret: { name: app-generated } }
  data:
    - match:
        secretKey: token
        remoteRef: { remoteKey: eso-push/app, property: token }
```

## JWKS — URL et usage

**URL publiées par l'API publique du vcluster ESO**
- Issuer (`iss`) : `https://<eso-api-host>`
- Découverte OIDC : `https://<eso-api-host>/.well-known/openid-configuration`
- JWKS : `https://<eso-api-host>/openid/v1/jwks`
- Audience (`aud`) : `openbao`
- Sujet read (`sub`) : `system:serviceaccount:eso-read:eso-openbao-auth`
- Sujet write (`sub`) : `system:serviceaccount:eso-write:eso-openbao-auth`

**Vérifier**
```bash
curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer, jwks_uri}'
curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'
for ns in eso-read eso-write; do
  T=$(kubectl --kubeconfig <B> -n "$ns" create token eso-openbao-auth --audience=openbao --duration=10m)
  echo "$T" | cut -d. -f2 | base64 -d 2>/dev/null | jq --arg ns "$ns" '{ns:$ns,iss,aud,sub}'
done
```

**Usage** : OpenBao récupère les clés via `jwks_uri` (ou `jwks_url`) et vérifie la signature
du jeton présenté par ESO à `auth/jwt/login`. Le jeton n'est jamais présenté à l'API du
vcluster B par OpenBao ; seul ESO le génère localement via `TokenRequest`.

## Risks / Trade-offs

- **Émetteur actuel ≠ host public** → vérifier
  `kubectl get --raw /.well-known/openid-configuration` sur le vcluster B ; si l'`issuer`
  est interne, l'aligner via `--service-account-issuer` et redémarrer le control plane.
- **Drapeau `--service-account-issuer` en doublon** (vcluster a peut-être un défaut) →
  vérifier la découverte après déploiement ; si doublon, basculer sur
  `controlPlane.endpoint` ou consolider l'extraArg.
- **CA custom de l'API k8s** : sans `oidc_discovery_ca_pem`/`jwks_ca_pem` côté OpenBao, la
  validation TLS du JWKS échoue. Prévoir la distribution et le renouvellement de cette CA.
  Côté ESO, OpenBao a un certificat valide (aucune CA custom requise).
- **Crossplane provider-vault** → installer le provider et fournir un token de bootstrap
  avec les droits requis (`auth/jwt/*`, `sys/policies/acl/*`) ; sans lui, les MR restent
  `NotReady`. Ce token est un credential de gestion, distinct de l'identité ESO.
- **Deux namespaces / deux SA** → créer `eso-read` et `eso-write`, un SA
  `eso-openbao-auth` par namespace, et câbler chaque `bound_claims.sub`. Une erreur de
  `sub` casse le login ; un Store pointant le mauvais Store/SA est détecté par les tests
  négatifs. Vérifier le RBAC ESO cross-namespace (`serviceaccounts/token`).
- **Droits d'écriture** → confinés à la policy write sur `eso-push/*` ; le rôle read reste
  strictement lecture.
- **Secret source du push** → l'exemple contient une valeur factice ; ne jamais committer
  de vraie valeur, l'injecter par un autre canal.
- **Rotation des clés de signature** → OpenBao recharge le JWKS ; documenter la fenêtre de
  grâce et vérifier après upgrade vcluster.
- **API déjà publiques** → surface existante acceptée ; s'assurer que l'authentification
  native de l'API reste active pour les autres chemins (pas de `--anonymous-auth=true`).
- **Distro non-`k8s`** (k3s) → l'emplacement des `extraArgs` diffère ; cassure de l'émetteur
  si mal placé. Vérifier la distro active en v0.35.
- **RBAC ESO pour `TokenRequest`** → confirmer que le chart autorise
  `create serviceaccounts/token` sur le SA cible (interne au vcluster B).

## Migration Plan

1. Vérifier le host public existant de l'API du vcluster B et extraire la CA custom du
   proxy vcluster (fournie à OpenBao). Vérifier que le certificat d'OpenBao est valide
   (CA publique).
2. Appliquer les values vcluster B (issuer aligné + SAN) si l'émetteur diffère ; vérifier
   la découverte et le JWKS via le host public (avec la CA custom du vcluster).
3. Appliquer les MR Crossplane (`openbao/`) : ProviderConfig, `AuthBackend` JWT (JWKS +
   CA custom), policies et rôles read/write.
4. Créer les namespaces `eso-read`/`eso-write` et leurs SAs, déployer les deux Stores puis
   les exemples `eso/` (ExternalSecret sur le Store read, PushSecret sur le Store write)
   et vérifier pull/push.
5. Rollback : supprimer les exemples, les deux Stores, les namespaces/SAs, les
   rôles/policies ; restaurer les `extraArgs` d'origine et redémarrer le control plane
   vcluster B.

## Open Questions

- Version du CRD `PushSecret` installée (`v1alpha1` retenu dans l'exemple).
- Nom réel du mount KV et des préfixes (hypothèse `secret/` + `eso/` / `eso-push/`).
- Provenance et rotation de la CA custom du vcluster ESO et fenêtre de renouvellement.
- Hosts réels (`<eso-api-host>`, `<openbao-host>`).
