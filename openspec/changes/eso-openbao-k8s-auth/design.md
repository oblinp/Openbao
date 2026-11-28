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
- **Les ingress des deux vclusters sont en TLS passthrough.** L'ingress ne termine pas TLS :
  il transmet la connexion au proxy vcluster / à OpenBao, et le certificat présenté est
  celui du backend (CA interne). Il faut donc distribuer les CA : CA du proxy du vcluster
  ESO vers OpenBao, et CA d'OpenBao vers ESO. Le passthrough ne permet ni filtrage par
  chemin ni terminaison TLS à l'ingress.
- Voir `proposal.md` pour la motivation et `specs/secrets/eso-openbao-auth/spec.md` pour
  les exigences. Hypothèses retenues : KV v2 sur le mount `secret`, préfixes `eso/` (pull)
  et `eso-push/` (push), CA internes (passthrough). Hosts placeholders : `<eso-api-host>`
  (API publique du vcluster ESO, p. ex. `eso.k8s.example.net`) et `<openbao-host>`
  (OpenBao, p. ex. `openbao.example.net`).

## Goals / Non-Goals

**Goals:**
- ESO s'authentifie sur OpenBao via la signature JWKS du vcluster B, sans credential
  statique inter-cluster ni `TokenReview`.
- Réutiliser l'ingress public existant de l'API du vcluster B pour l'OIDC/JWKS.
- Séparer strictement les droits : policy/rôle read pour le pull, policy/rôle write pour
  le push, et un `SecretStore` par flux.
- Établir la confiance TLS avec les CA internes des deux côtés (ingress passthrough).

**Non-Goals:**
- Créer un nouvel Ingress ou modifier l'architecture d'exposition des API.
- Fédérer d'autres consommateurs (un rôle read + un rôle write, un seul SA).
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

### 5. Policies et rôles read/write séparés
Deux policies distinctes :
- `eso-openbao-read` : read `secret/data/eso/*`, read+list `secret/metadata/eso/*`.
- `eso-openbao-write` : create+read+update `secret/data/eso-push/*`,
  create+read+update+list `secret/metadata/eso-push/*`.

Deux rôles distincts (`eso-openbao-read`, `eso-openbao-write`) partagent le même binding
(`iss`/`aud`/`sub` = SA ESO) mais attachent chacun leur policy. Un token read ne peut pas
écrire ; un token write ne peut pas lire le préfixe de pull.

### 6. ESO via `provider.vault.auth.jwt.kubernetesServiceAccountToken`
ESO demande un jeton projeté court (audience `openbao`) à l'API de son propre vcluster et
le présente à OpenBao. Alternative écartée : `auth.kubernetes` (nécessite TokenReview) et
`tokenSecretRef`/AppRole (credential statique).

### 7. Deux `SecretStore` namespaced, un par flux
Les exemples (`eso/`) utilisent deux Stores dans `external-secrets` :
- `openbao` (role `eso-openbao-read`) pour les `ExternalSecret` ;
- `openbao-push` (role `eso-openbao-write`) pour les `PushSecret`.

Chaque Store ne dispose que des droits de son rôle ; un `PushSecret` branché sur le Store
read échoue, et un `ExternalSecret` n'a pas accès au préfixe de push.

### 8. Distribuer les CA internes (passthrough)
- **OpenBao → vcluster ESO** : OpenBao fait confiance à la CA qui signe le certificat du
  proxy du vcluster B, via `oidc_discovery_ca_pem` (ou `jwks_ca_pem` en variante). La CA
  s'extrait de la chaîne présentée sur `<eso-api-host>` (ou du secret de certs du vcluster).
- **ESO → OpenBao** : chaque `SecretStore` référence la CA d'OpenBao via `caProvider`
  (ConfigMap `openbao-ca`, clé `ca.crt`).
Alternative écartée : `tlsSkipVerify`/insecure (désactive la vérification) ou CA publique
(impossible en passthrough puisque l'ingress ne termine pas TLS).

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

### OpenBao (vcluster A)

```bash
bao auth enable jwt
# passthrough : fournir la CA qui signe le certificat du proxy vcluster ESO
bao write auth/jwt/config \
  oidc_discovery_url="https://<eso-api-host>" \
  oidc_discovery_ca_pem=@vclusterB-ca.pem
# variante sans découverte :
# bao write auth/jwt/config \
#   jwks_url="https://<eso-api-host>/openid/v1/jwks" \
#   jwks_ca_pem=@vclusterB-ca.pem \
#   bound_issuer="https://<eso-api-host>"

# Policy READ (pull) — lecture seule
bao policy write eso-openbao-read - <<'EOT'
path "secret/data/eso/*"     { capabilities = ["read"] }
path "secret/metadata/eso/*" { capabilities = ["read", "list"] }
EOT

# Policy WRITE (push) — écriture sur préfixe distinct
bao policy write eso-openbao-write - <<'EOT'
path "secret/data/eso-push/*"     { capabilities = ["create", "read", "update"] }
path "secret/metadata/eso-push/*" { capabilities = ["create", "read", "update", "list"] }
EOT

# Rôle READ
bao write auth/jwt/role/eso-openbao-read \
  role_type=jwt user_claim=sub \
  bound_audiences=openbao \
  bound_issuer="https://<eso-api-host>" \
  bound_claims='{"sub":"system:serviceaccount:external-secrets:eso-openbao-auth"}' \
  token_policies=eso-openbao-read token_ttl=1h

# Rôle WRITE
bao write auth/jwt/role/eso-openbao-write \
  role_type=jwt user_claim=sub \
  bound_audiences=openbao \
  bound_issuer="https://<eso-api-host>" \
  bound_claims='{"sub":"system:serviceaccount:external-secrets:eso-openbao-auth"}' \
  token_policies=eso-openbao-write token_ttl=1h
```

### ESO (vcluster B) — exemples

Fichiers complets dans `eso/` (`secretstore-openbao.yaml`,
`secretstore-openbao-push.yaml`, `externalsecret-openbao.yaml`,
`pushsecret-openbao.yaml`).

```yaml
# Store READ (pull)
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao, namespace: external-secrets }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      caProvider:
        type: ConfigMap
        name: openbao-ca
        key: ca.crt
      auth:
        jwt:
          path: jwt
          role: eso-openbao-read
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth, namespace: external-secrets }
            audiences: [openbao]
            expirationSeconds: 600
---
# Store WRITE (push)
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao-push, namespace: external-secrets }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      caProvider:
        type: ConfigMap
        name: openbao-ca
        key: ca.crt
      auth:
        jwt:
          path: jwt
          role: eso-openbao-write
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth, namespace: external-secrets }
            audiences: [openbao]
            expirationSeconds: 600
```

```yaml
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata: { name: app-from-openbao, namespace: external-secrets }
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
metadata: { name: app-to-openbao, namespace: external-secrets }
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
- Sujet (`sub`) : `system:serviceaccount:external-secrets:eso-openbao-auth`

**Vérifier**
```bash
curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer, jwks_uri}'
curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'
TOKEN=$(kubectl --kubeconfig <B> -n external-secrets create token eso-openbao-auth --audience=openbao --duration=10m)
echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | jq '{iss,aud,sub}'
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
- **TLS passthrough / CA internes** : le certificat présenté est celui du backend (CA
  interne). Sans `oidc_discovery_ca_pem`/`jwks_ca_pem` côté OpenBao ou `caProvider` côté
  ESO, les connexions TLS échouent. Prévoir la distribution et le renouvellement des CA.
- **Deux Stores à maintenir** → un Store par flux ; risque de pointer un `ExternalSecret`
  vers le Store write (ou l'inverse). Mitigation : nommage explicite (`openbao` read,
  `openbao-push` write) et tests négatifs.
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

1. Vérifier le host public existant de l'API du vcluster B (passthrough) et extraire la CA
   du proxy vcluster ; extraire la CA qui signe le certificat HTTPS d'OpenBao.
2. Appliquer les values vcluster B (issuer aligné + SAN) si l'émetteur diffère ; vérifier
   la découverte et le JWKS via le host public (avec la CA du vcluster).
3. Configurer OpenBao (`auth/jwt` avec `oidc_discovery_ca_pem`/`jwks_ca_pem`, policies et
   rôles read/write).
4. Déployer le ConfigMap `openbao-ca`, les deux Stores puis les exemples `eso/`
   (ExternalSecret sur le Store read, PushSecret sur le Store write) et vérifier pull/push.
5. Rollback : supprimer les exemples, les deux Stores, les rôles/policies ; restaurer les
   `extraArgs` d'origine et redémarrer le control plane vcluster B.

## Open Questions

- Emplacement des Stores d'exemple : namespace `external-secrets` (retenu) ou namespace
  applicatif dédié.
- Version du CRD `PushSecret` installée (`v1alpha1` retenu dans l'exemple).
- Nom réel du mount KV et des préfixes (hypothèse `secret/` + `eso/` / `eso-push/`).
- Provenance et rotation des CA internes (secret de certs vcluster / cert-manager OpenBao)
  et fenêtre de renouvellement à documenter.
- Hosts réels (`<eso-api-host>`, `<openbao-host>`).
