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
- Voir `proposal.md` pour la motivation et `specs/secrets/eso-openbao-auth/spec.md` pour
  les exigences. Hypothèses retenues : KV v2 sur le mount `secret`, préfixe `eso/`, CA TLS
  publique sur les Ingress (pas de `caBundle` côté ESO). Hosts placeholders :
  `<eso-api-host>` (API publique du vcluster ESO, p. ex. `eso.k8s.example.net`) et
  `<openbao-host>` (OpenBao, p. ex. `openbao.example.net`).

## Goals / Non-Goals

**Goals:**
- ESO s'authentifie sur OpenBao via la signature JWKS du vcluster B, sans credential
  statique inter-cluster ni `TokenReview`.
- Réutiliser l'ingress public existant de l'API du vcluster B pour l'OIDC/JWKS.
- Accès KV au moindre privilège, borné au ServiceAccount ESO.

**Non-Goals:**
- Créer un nouvel Ingress ou modifier l'architecture d'exposition des API.
- Écrire (PushSecret) vers OpenBao.
- Fédérer d'autres consommateurs (un seul rôle, un seul SA).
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

### 3. Réutiliser l'ingress public existant (pas de nouvel Ingress)
Les endpoints `/.well-known/openid-configuration` et `/openid/v1/jwks` sont servis par
l'API du vcluster B, donc déjà routés par l'ingress public existant. Les autres chemins
restent protégés par l'authentification native de l'API. Alternative écartée : Ingress
JWKS-only dédié (inutile puisque l'API est déjà publique) ; TLSRoute/passthrough (pas de
filtrage par chemin).

### 4. OpenBao configuré par découverte OIDC
`auth/jwt/config` utilise `oidc_discovery_url` (qui pointe vers le JSON de découverte, donc
`jwks_uri`). Variante supportée : `jwks_url` + `bound_issuer` explicites si la découverte
n'est pas fiable.

### 5. Rôle borné `iss`/`aud`/`sub` + policy least-privilege
Le rôle n'accepte que le SA `external-secrets/eso-openbao-auth`, avec l'audience
`openbao`, et une policy limitée à `secret/data/eso/*` (read) et `secret/metadata/eso/*`
(read, list).

### 6. ESO via `provider.vault.auth.jwt.kubernetesServiceAccountToken`
ESO demande un jeton projeté court (audience `openbao`) à l'API de son propre vcluster et
le présente à OpenBao. Alternative écartée : `auth.kubernetes` (nécessite TokenReview) et
`tokenSecretRef`/AppRole (credential statique).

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
bao write auth/jwt/config oidc_discovery_url="https://<eso-api-host>"
# variante sans découverte :
# bao write auth/jwt/config \
#   jwks_url="https://<eso-api-host>/openid/v1/jwks" \
#   bound_issuer="https://<eso-api-host>"

bao policy write eso-openbao-read - <<'EOT'
path "secret/data/eso/*"     { capabilities = ["read"] }
path "secret/metadata/eso/*" { capabilities = ["read", "list"] }
EOT

bao write auth/jwt/role/eso-openbao \
  role_type=jwt user_claim=sub \
  bound_audiences=openbao \
  bound_issuer="https://<eso-api-host>" \
  bound_claims='{"sub":"system:serviceaccount:external-secrets:eso-openbao-auth"}' \
  token_policies=eso-openbao-read token_ttl=1h
```

### ESO (vcluster B) — ClusterSecretStore

```yaml
apiVersion: external-secrets.io/v1
kind: ClusterSecretStore
metadata:
  name: openbao
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      auth:
        jwt:
          path: jwt
          role: eso-openbao
          kubernetesServiceAccountToken:
            serviceAccountRef:
              name: eso-openbao-auth
              namespace: external-secrets
            audiences: [openbao]
            expirationSeconds: 600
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
- **TLS de l'ingress public** : terminaison TLS avec CA publique (pas de CA à configurer
  côté OpenBao) vs passthrough (certificat vcluster auto-signé → `jwks_ca_pem` nécessaire).
  Vérifier le mode existant avant de configurer OpenBao.
- **Rotation des clés de signature** → OpenBao recharge le JWKS ; documenter la fenêtre de
  grâce et vérifier après upgrade vcluster.
- **API déjà publiques** → surface existante acceptée ; s'assurer que l'authentification
  native de l'API reste active pour les autres chemins (pas de `--anonymous-auth=true`).
- **Distro non-`k8s`** (k3s) → l'emplacement des `extraArgs` diffère ; cassure de l'émetteur
  si mal placé. Vérifier la distro active en v0.35.
- **RBAC ESO pour `TokenRequest`** → confirmer que le chart autorise
  `create serviceaccounts/token` sur le SA cible (interne au vcluster B).

## Migration Plan

1. Vérifier le host public existant de l'API du vcluster B et son mode TLS.
2. Appliquer les values vcluster B (issuer aligné + SAN) si l'émetteur diffère ; vérifier
   la découverte et le JWKS via le host public.
3. Configurer OpenBao (`auth/jwt`, config, policy, rôle).
4. Déployer le `ClusterSecretStore` ESO (`auth.jwt`), puis un `ExternalSecret` de test.
5. Rollback : supprimer le store/role/policy ; restaurer les `extraArgs` d'origine et
   redémarrer le control plane vcluster B.

## Open Questions

- Nom réel du mount KV et du préfixe (hypothèse `secret/` + `eso/`).
- CA TLS de l'ingress public : publique (hypothèse) ou interne (alors `caBundle` et
  `jwks_ca_pem`).
- Hosts réels (`<eso-api-host>`, `<openbao-host>`).
