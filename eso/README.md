# Exemples ESO → OpenBao

Manifestes d'exemple à appliquer dans le **vcluster ESO** (namespace `external-secrets`).
Ils utilisent un `SecretStore` namespaced `openbao` authentifié par le SA
`eso-openbao-auth` (JWT/OIDC, audience `openbao`).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `secretstore-openbao.yaml` | `SecretStore` ciblant OpenBao (provider vault, `auth.jwt`) |
| `externalsecret-openbao.yaml` | `ExternalSecret` : pull `secret/eso/app` → Secret K8s |
| `pushsecret-openbao.yaml` | `PushSecret` : push Secret K8s → `secret/eso-push/app` |

## Prérequis

- `vcluster/eso-values.yaml` appliqué (émetteur OIDC/JWKS aligné).
- OpenBao configuré : `auth/jwt`, policy `eso-openbao-kv`, rôle `eso-openbao`
  (voir `vcluster/README.md`).
- Dans OpenBao, le secret de pull `eso/app` doit exister :
  `bao kv put secret/eso/app username=demo password=s3cr3t`.
- Le chart ESO doit pouvoir créer des jetons pour `eso-openbao-auth`
  (`serviceaccounts/token` en `create`).

## Application

```bash
kubectl --kubeconfig <B> apply -f eso/secretstore-openbao.yaml
kubectl --kubeconfig <B> apply -f eso/externalsecret-openbao.yaml
kubectl --kubeconfig <B> apply -f eso/pushsecret-openbao.yaml

kubectl --kubeconfig <B> -n external-secrets get secretstore,externalsecret,pushsecret
kubectl --kubeconfig <B> -n external-secrets get secret app-from-openbao
```

## Vérifier le push côté OpenBao

```bash
bao kv get secret/eso-push/app
```

## Périmètre d'accès (policy `eso-openbao-kv`)

- Pull (lecture) : `secret/data/eso/*` (read), `secret/metadata/eso/*` (read, list).
- Push (écriture) : `secret/data/eso-push/*` (create, read, update),
  `secret/metadata/eso-push/*` (create, read, update, list).

Pour une isolation stricte pull/push, créer un second `SecretStore`/rôle limité à
l'écriture et restreindre le rôle de pull à la lecture seule.
