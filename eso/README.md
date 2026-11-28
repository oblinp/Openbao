# Exemples ESO → OpenBao

Manifestes d'exemple à appliquer dans le **vcluster ESO** (namespace `external-secrets`).
La lecture et l'écriture sont **séparées** : un `SecretStore` read et un `SecretStore`
write, chacun avec un rôle OpenBao distinct et une policy distincte.

TLS : OpenBao est exposé sur une **ingress dédiée avec un certificat valide** (CA
publique), donc **aucune CA custom n'est nécessaire côté ESO**. (Les API k8s ont, elles,
une CA custom ; c'est OpenBao qui doit la connaître, cf. `vcluster/README.md`.)

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `secretstore-openbao.yaml` | `SecretStore` **read** `openbao` (rôle `eso-openbao-read`) |
| `secretstore-openbao-push.yaml` | `SecretStore` **write** `openbao-push` (rôle `eso-openbao-write`) |
| `externalsecret-openbao.yaml` | `ExternalSecret` : pull `secret/eso/app` via `openbao` |
| `pushsecret-openbao.yaml` | `PushSecret` : push Secret K8s → `secret/eso-push/app` via `openbao-push` |

## Prérequis

- `vcluster/eso-values.yaml` appliqué (émetteur OIDC/JWKS aligné).
- OpenBao configuré : `auth/jwt` (avec la CA custom de l'API du vcluster ESO), policies
  `eso-openbao-read` et `eso-openbao-write`, rôles `eso-openbao-read` et
  `eso-openbao-write` (voir `vcluster/README.md`).
- Dans OpenBao, le secret de pull `eso/app` doit exister :
  `bao kv put secret/eso/app username=demo password=s3cr3t`.
- Le chart ESO doit pouvoir créer des jetons pour `eso-openbao-auth`
  (`serviceaccounts/token` en `create`).

## Application

```bash
kubectl --kubeconfig <B> apply -f eso/secretstore-openbao.yaml
kubectl --kubeconfig <B> apply -f eso/secretstore-openbao-push.yaml
kubectl --kubeconfig <B> apply -f eso/externalsecret-openbao.yaml
kubectl --kubeconfig <B> apply -f eso/pushsecret-openbao.yaml

kubectl --kubeconfig <B> -n external-secrets get secretstore,externalsecret,pushsecret
kubectl --kubeconfig <B> -n external-secrets get secret app-from-openbao
```

## Vérifier le push côté OpenBao

```bash
bao kv get secret/eso-push/app
```

## Périmètre d'accès (policies séparées)

- `eso-openbao-read` (pull) : read `secret/data/eso/*`, read+list `secret/metadata/eso/*`.
  Aucun droit d'écriture.
- `eso-openbao-write` (push) : create+read+update `secret/data/eso-push/*`,
  create+read+update+list `secret/metadata/eso-push/*`. Aucun accès au préfixe de pull.

Chaque `SecretStore` référence un rôle distinct : le Store read ne peut pas écrire, le
Store write ne peut pas lire le préfixe de pull.
