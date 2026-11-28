# Exemples ESO → OpenBao (deux namespaces)

Manifestes d'exemple à appliquer dans le **vcluster ESO**. La lecture et l'écriture sont
séparées **par namespace** : `eso-read` (pull) et `eso-write` (push), chacune avec son SA
`eso-openbao-auth` et son `SecretStore`.

TLS : OpenBao est exposé sur une **ingress dédiée avec un certificat valide** (CA
publique), donc **aucune CA custom n'est nécessaire côté ESO**. (Les API k8s ont une CA
custom ; c'est OpenBao qui la connaît, cf. `vcluster/README.md`.)

## Arborescence

| Fichier | Rôle |
| --- | --- |
| `read/namespace.yaml` | Namespace `eso-read` |
| `read/serviceaccount.yaml` | SA `eso-openbao-auth` dans `eso-read` |
| `read/secretstore.yaml` | `SecretStore` read `openbao` (rôle `eso-openbao-read`) |
| `read/externalsecret.yaml` | `ExternalSecret` : pull `secret/eso/app` |
| `write/namespace.yaml` | Namespace `eso-write` |
| `write/serviceaccount.yaml` | SA `eso-openbao-auth` dans `eso-write` |
| `write/secretstore.yaml` | `SecretStore` write `openbao-push` (rôle `eso-openbao-write`) |
| `write/pushsecret.yaml` | Secret source factice + `PushSecret` vers `secret/eso-push/app` |

## Prérequis

- `vcluster/eso-values.yaml` appliqué (émetteur OIDC/JWKS aligné).
- OpenBao configuré : `auth/jwt` (avec la CA custom de l'API k8s), policies
  `eso-openbao-read` et `eso-openbao-write`, rôles `eso-openbao-read` (sub
  `system:serviceaccount:eso-read:eso-openbao-auth`) et `eso-openbao-write` (sub
  `system:serviceaccount:eso-write:eso-openbao-auth`).
- Le contrôleur ESO (`external-secrets`) peut créer des jetons pour les SAs de `eso-read`
  et `eso-write` (`serviceaccounts/token` en `create`).
- Dans OpenBao, le secret de pull `eso/app` doit exister :
  `bao kv put secret/eso/app username=demo password=s3cr3t`.

## Application

```bash
# Pull
kubectl --kubeconfig <B> apply -f eso/read/namespace.yaml -f eso/read/serviceaccount.yaml
kubectl --kubeconfig <B> apply -f eso/read/secretstore.yaml -f eso/read/externalsecret.yaml

# Push
kubectl --kubeconfig <B> apply -f eso/write/namespace.yaml -f eso/write/serviceaccount.yaml
kubectl --kubeconfig <B> apply -f eso/write/secretstore.yaml -f eso/write/pushsecret.yaml
```

## Vérifier

```bash
kubectl --kubeconfig <B> -n eso-read get secretstore,externalsecret
kubectl --kubeconfig <B> -n eso-write get secretstore,pushsecret
kubectl --kubeconfig <B> -n eso-read get secret app-from-openbao
bao kv get secret/eso-push/app
```

## Périmètre d'accès (policies et namespaces séparés)

- `eso-openbao-read` (pull, ns `eso-read`) : read `secret/data/eso/*`, read+list
  `secret/metadata/eso/*`. Aucun droit d'écriture.
- `eso-openbao-write` (push, ns `eso-write`) : create+read+update
  `secret/data/eso-push/*`, create+read+update+list `secret/metadata/eso-push/*`. Aucun
  accès au préfixe de pull.

Chaque rôle est lié au `sub` de son namespace : un jeton de `eso-read` est refusé par le
rôle `eso-openbao-write` (et inversement).
