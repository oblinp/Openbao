# Identité Kubernetes d'ESO via JWKS

Ce document décrit l'endpoint OIDC/JWKS servi par l'**API k8s publique existante** du
vcluster ESO (v0.35) et son usage pour permettre à OpenBao de valider l'identité
Kubernetes d'ESO **sans `TokenReview`**.

Les deux clusters (OpenBao et ESO) exposent déjà leur API k8s via un ingress public : on
réutilise celui du vcluster ESO, sans créer de nouvel Ingress.

## URL publiées par l'API publique du vcluster ESO

| Élément | Valeur |
| --- | --- |
| Issuer (`iss`) | `https://<eso-api-host>` |
| Découverte OIDC | `https://<eso-api-host>/.well-known/openid-configuration` |
| JWKS | `https://<eso-api-host>/openid/v1/jwks` |
| Audience (`aud`) | `openbao` |
| Sujet read (`sub`) | `system:serviceaccount:eso-read:eso-openbao-auth` |
| Sujet write (`sub`) | `system:serviceaccount:eso-write:eso-openbao-auth` |

Le `iss` des jetons correspond au host public fixé par `--service-account-issuer` (aligné
sur l'ingress existant). Le `jwks_uri` du document de découverte doit pointer vers
`.../openid/v1/jwks`.

## Vérifications

```bash
# Découverte : issuer + jwks_uri (via l'ingress public existant)
curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer, jwks_uri}'

# Clés publiques disponibles
curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'

# Jetons de test (un par namespace) et vérification des claims
for ns in eso-read eso-write; do
  T=$(kubectl --kubeconfig <B> -n "$ns" create token eso-openbao-auth --audience=openbao --duration=10m)
  echo "$T" | cut -d. -f2 | base64 -d 2>/dev/null | jq --arg ns "$ns" '{ns:$ns,iss,aud,sub}'
done
```

Attendu : `iss` = host public, `aud` contient `openbao`, `sub` =
`system:serviceaccount:<ns>:eso-openbao-auth`.

## Usage côté OpenBao

En production, cette configuration est gérée par les **MR Crossplane** (`openbao/`). Les
commandes `bao` ci-dessous sont la référence équivalente (vérification/dépannage), avec
`bound_issuer` porté par le backend (`oidc_discovery_url` ou `jwks_url` + `bound_issuer`).

```bash
bao auth enable jwt

# Ingress en TLS passthrough : fournir la CA qui signe le certificat du proxy vcluster.
# Option A : découverte OIDC (récupère jwks_uri automatiquement)
bao write auth/jwt/config \
  oidc_discovery_url="https://<eso-api-host>" \
  oidc_discovery_ca_pem=@vclusterB-ca.pem

# Option B : sans découverte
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

# Rôle READ (SA du namespace eso-read)
# bound_issuer est porté par le backend (config ci-dessus), pas par le rôle.
bao write auth/jwt/role/eso-openbao-read \
  role_type=jwt user_claim=sub \
  bound_audiences=openbao \
  bound_claims='{"iss":"https://<eso-api-host>","sub":"system:serviceaccount:eso-read:eso-openbao-auth"}' \
  token_policies=eso-openbao-read token_ttl=1h

# Rôle WRITE (SA du namespace eso-write)
bao write auth/jwt/role/eso-openbao-write \
  role_type=jwt user_claim=sub \
  bound_audiences=openbao \
  bound_claims='{"iss":"https://<eso-api-host>","sub":"system:serviceaccount:eso-write:eso-openbao-auth"}' \
  token_policies=eso-openbao-write token_ttl=1h
```

## Usage côté ESO (deux namespaces)

Exemples complets dans `eso/read/` (pull) et `eso/write/` (push) : chaque namespace a son
SA `eso-openbao-auth` et son `SecretStore`.

```yaml
# eso-read — Store READ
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
# eso-write — Store WRITE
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

- `eso-read` : `ExternalSecret` via le Store read `openbao`, lit `secret/eso/*`.
- `eso-write` : `PushSecret` via le Store write `openbao-push`, écrit `secret/eso-push/*`.

## TLS — CA custom des API k8s

Les API k8s utilisent une **CA custom** (ingress passthrough) : OpenBao doit faire confiance
à la CA qui signe le certificat du proxy du vcluster ESO.

OpenBao, en revanche, est exposé sur une **ingress dédiée avec un certificat valide**
(CA publique) : **aucune CA custom à fournir côté ESO**.

```bash
# CA du proxy du vcluster ESO (à fournir à OpenBao via oidc_discovery_ca_pem/jwks_ca_pem)
openssl s_client -connect <eso-api-host>:443 -servername <eso-api-host> -showcerts </dev/null 2>/dev/null \
  | awk '/BEGIN CERTIFICATE/{c=1} c{print} /END CERTIFICATE/{c=0}' > chain-eso.pem
# le certificat racine de la chaîne (dernier bloc) est la CA de confiance
```

- OpenBao → vcluster ESO : `oidc_discovery_ca_pem` (ou `jwks_ca_pem`) = CA custom du proxy vcluster.
- ESO → OpenBao : certificat valide (CA publique) → rien à configurer.

## Notes de sécurité / exploitation

- OpenBao ne contacte jamais l'API du vcluster B : il récupère uniquement le JWKS public
  et vérifie la signature. Seul ESO génère son jeton via `TokenRequest`, dans son cluster.
- L'ingress public expose toute l'API : s'assurer que l'authentification native reste
  active (pas d'`--anonymous-auth=true`) et que seuls découverte/JWKS sont anonymes.
- CA custom des API k8s : `<eso-api-host>` doit être dans `proxy.extraSANs` et la CA du
  proxy vcluster fournie à OpenBao, sinon la validation TLS du JWKS échoue. Côté ESO,
  OpenBao a un certificat valide (aucune CA à configurer).
- La rotation des clés de signature du vcluster est prise en compte au rechargement du
  JWKS par OpenBao ; prévoir une fenêtre de grâce et vérifier après upgrade.
