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
| Sujet (`sub`) | `system:serviceaccount:external-secrets:eso-openbao-auth` |

Le `iss` des jetons correspond au host public fixé par `--service-account-issuer` (aligné
sur l'ingress existant). Le `jwks_uri` du document de découverte doit pointer vers
`.../openid/v1/jwks`.

## Vérifications

```bash
# Découverte : issuer + jwks_uri (via l'ingress public existant)
curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer, jwks_uri}'

# Clés publiques disponibles
curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'

# Jeton de test et vérification des claims
TOKEN=$(kubectl --kubeconfig <B> -n external-secrets create token eso-openbao-auth --audience=openbao --duration=10m)
echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | jq '{iss,aud,sub}'
```

Attendu : `iss` = host public, `aud` contient `openbao`, `sub` = SA ESO.

## Usage côté OpenBao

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

## Usage côté ESO

Exemples complets dans `eso/` : deux `SecretStore` (read + write), `ExternalSecret` (pull)
et `PushSecret` (push).

```yaml
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao, namespace: external-secrets }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      caProvider:                       # TLS passthrough : CA d'OpenBao
        type: ConfigMap
        name: openbao-ca
        key: ca.crt
      auth:
        jwt:
          path: jwt
          role: eso-openbao-read          # Store READ
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth, namespace: external-secrets }
            audiences: [openbao]
            expirationSeconds: 600
---
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: { name: openbao-push, namespace: external-secrets }
spec:
  provider:
    vault:
      server: https://<openbao-host>
      path: secret
      version: v2
      caProvider:                       # TLS passthrough : CA d'OpenBao
        type: ConfigMap
        name: openbao-ca
        key: ca.crt
      auth:
        jwt:
          path: jwt
          role: eso-openbao-write         # Store WRITE
          kubernetesServiceAccountToken:
            serviceAccountRef: { name: eso-openbao-auth, namespace: external-secrets }
            audiences: [openbao]
            expirationSeconds: 600
```

- `ExternalSecret` : utilise le Store read `openbao`, lit `secret/eso/*`.
- `PushSecret` : utilise le Store write `openbao-push`, écrit `secret/eso-push/*`.

## TLS passthrough — distribution des CA

L'ingress ne termine pas TLS : le certificat présenté est celui du backend (CA interne).

```bash
# CA du proxy du vcluster ESO (à fournir à OpenBao via oidc_discovery_ca_pem/jwks_ca_pem)
openssl s_client -connect <eso-api-host>:443 -servername <eso-api-host> -showcerts </dev/null 2>/dev/null \
  | awk '/BEGIN CERTIFICATE/{c=1} c{print} /END CERTIFICATE/{c=0}' > chain-eso.pem
# le certificat racine de la chaîne (dernier bloc) est la CA de confiance

# CA servant le certificat HTTPS d'OpenBao (à placer dans le ConfigMap `openbao-ca` côté ESO)
openssl s_client -connect <openbao-host>:443 -servername <openbao-host> -showcerts </dev/null 2>/dev/null \
  | awk '/BEGIN CERTIFICATE/{c=1} c{print} /END CERTIFICATE/{c=0}' > chain-openbao.pem
```

- OpenBao → vcluster ESO : `oidc_discovery_ca_pem` (ou `jwks_ca_pem`) = CA du proxy vcluster.
- ESO → OpenBao : `caProvider` (ConfigMap `openbao-ca`) = CA d'OpenBao.

## Notes de sécurité / exploitation

- OpenBao ne contacte jamais l'API du vcluster B : il récupère uniquement le JWKS public
  et vérifie la signature. Seul ESO génère son jeton via `TokenRequest`, dans son cluster.
- L'ingress public expose toute l'API : s'assurer que l'authentification native reste
  active (pas d'`--anonymous-auth=true`) et que seuls découverte/JWKS sont anonymes.
- TLS passthrough : `<eso-api-host>` doit être dans `proxy.extraSANs` et les CA internes
  doivent être distribuées des deux côtés, sinon les connexions TLS échouent.
- La rotation des clés de signature du vcluster est prise en compte au rechargement du
  JWKS par OpenBao ; prévoir une fenêtre de grâce et vérifier après upgrade.
