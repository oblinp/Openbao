# OpenBao — configuration via Crossplane (provider-vault)

La configuration OpenBao (auth JWT, policies, rôles) est déclarative, gérée par
**Crossplane `provider-vault`** (Upbound, Upjet v4.1.1) avec des **MR namespaced** :

| Ressource | API |
| --- | --- |
| `ProviderConfig` | `vault.m.upbound.io/v1beta1` (namespaced) |
| `AuthBackend` (JWT) | `jwt.vault.m.upbound.io/v1alpha1` |
| `AuthBackendRole` | `jwt.vault.m.upbound.io/v1alpha1` |
| `Policy` | `vault.vault.m.upbound.io/v1alpha1` |
| `Mount` (KV, optionnel) | `vault.vault.m.upbound.io/v1alpha1` |

Toutes les MR vivent dans le namespace **`openbao-config`** et référencent le
`ProviderConfig` `openbao` (même namespace).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `00-provider.yaml` | `Provider` Crossplane (install provider-vault v4.1.1) |
| `10-namespace.yaml` | Namespace `openbao-config` |
| `20-providerconfig.yaml` | `ProviderConfig` OpenBao + `secretRef` du token |
| `40-auth-backend-jwt.yaml` | `AuthBackend` JWT (JWKS + CA custom + issuer) |
| `50-policy-read.yaml` | `Policy` `eso-openbao-read` |
| `51-policy-write.yaml` | `Policy` `eso-openbao-write` |
| `60-role-read.yaml` | `AuthBackendRole` read (sub `eso-read`) |
| `61-role-write.yaml` | `AuthBackendRole` write (sub `eso-write`) |
| `30-mount-kv.yaml` | **Optionnel** : `Mount` KV v2 `secret` |
| `secret.example.yaml` | Exemple (ne pas committer la vraie valeur) |

## Prérequis

- Crossplane installé dans le cluster.
- Un token OpenBao de bootstrap capable de gérer `auth/jwt/*`,
  `sys/policies/acl/*` (et `sys/mounts/*` si le Mount KV est géré par Crossplane).
- Les placeholders à remplacer :
  - `<openbao-host>` (API OpenBao, certificat valide) ;
  - `<eso-api-host>` (API publique du vcluster ESO, issuer/JWKS) ;
  - `<VCLUSTER_B_CA_PEM>` (CA custom du proxy vcluster ESO).

## Application

```bash
# 1) Installer le provider et attendre les CRD
kubectl apply -f openbao/00-provider.yaml
kubectl wait --for=condition=Healthy provider/provider-vault --timeout=300s

# 2) Namespace + token (le Secret n'est pas versionné)
kubectl apply -f openbao/10-namespace.yaml
kubectl -n openbao-config create secret generic openbao-crossplane-token \
  --from-literal=token='<OPENBAO_TOKEN>'

# 3) Renseigner les placeholders dans 20-providerconfig.yaml et 40-auth-backend-jwt.yaml
#    (ou injecter la CA via une Composition Crossplane plutôt que l'inline)

# 4) Appliquer la configuration OpenBao (hors Mount KV optionnel)
kubectl apply -k openbao/

# 5) (option) gérer le Mount KV v2 si le mount `secret` n'existe pas déjà
# kubectl apply -f openbao/30-mount-kv.yaml
```

## Vérifier

```bash
kubectl -n openbao-config get providerconfig,authbackend,authbackendrole,policy
kubectl -n openbao-config get authbackendrole eso-openbao-read -o yaml
# lecture côté OpenBao (le CLI reste utile en vérification)
bao read auth/jwt/config
bao read auth/jwt/role/eso-openbao-read
bao read auth/jwt/role/eso-openbao-write
bao policy read eso-openbao-read
```

## Notes

- `AuthBackend.jwksCaPem` est un **champ chaîne** : le provider v4.1.1 n'expose **pas** de
  `jwksCaPemSecretRef` (seuls `oidcClientSecretSecretRef` et
  `oidcClientSecretWoSecretRef` existent, pour les secrets OIDC). Pour ne pas inliner la CA,
  utiliser une Composition Crossplane (`function-extra-resources` pour lire le Secret +
  `function-patch-and-transform` pour remplir `forProvider.jwksCaPem`). La CA étant un
  certificat public, l'inline reste acceptable.
- Les rôles utilisent `backendRef: { name: jwt }` : Crossplane attend que l'`AuthBackend`
  soit prêt avant de créer les rôles.
- La séparation read/write est portée par les policies et par le `sub` de chaque rôle
  (`eso-read` / `eso-write`) ; un jeton croisé est refusé.
