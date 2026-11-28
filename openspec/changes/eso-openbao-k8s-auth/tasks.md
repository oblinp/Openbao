# Tasks

## 1. Paramètres et prérequis

- [ ] 1.1 Relever le nom du vcluster ESO (release), son namespace hôte et le nom de son Service (= nom de release) ; vérifier avec `kubectl -n <ns> get svc` que le Service expose 443→8443
- [ ] 1.2 Confirmer que l'ingress public de l'API du vcluster ESO est en TLS passthrough et relever le host public ; vérifier `kubectl get ingress -n <ns>` et `curl -skI https://<eso-api-host>/`
- [ ] 1.3 Confirmer la distro du vcluster v0.35 (`k8s` par défaut ou `k3s`) ; si `k3s`, adapter l'emplacement des `extraArgs` dans `vcluster/eso-values.yaml`
- [ ] 1.4 Renseigner les hosts réels (`<eso-api-host>`, `<openbao-host>`), le mount KV et les préfixes (défaut `secret/` + `eso/` pull + `eso-push/` push), puis vérifier que ces valeurs remplacent tous les placeholders de `vcluster/eso-values.yaml`, `vcluster/README.md` et `eso/*.yaml`

## 2. vCluster ESO — émetteur OIDC/JWKS

- [ ] 2.1 Vérifier l'émetteur actuel : `kubectl --kubeconfig <B> get --raw /.well-known/openid-configuration | jq '{issuer,jwks_uri}'` ; s'il diffère de `https://<eso-api-host>`, appliquer `vcluster/eso-values.yaml` (issuer aligné + `api-audiences` + `proxy.extraSANs`) et vérifier le redémarrage (`kubectl -n <ns> rollout status statefulset/<release>`)
- [ ] 2.2 Vérifier la découverte OIDC via l'ingress public existant : `curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer,jwks_uri}'` renvoie l'issuer public et le `jwks_uri` attendus
- [ ] 2.3 Vérifier le JWKS via l'ingress public : `curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'` renvoie au moins une clé
- [ ] 2.4 Générer un jeton de test et vérifier ses claims : `kubectl --kubeconfig <B> -n external-secrets create token eso-openbao-auth --audience=openbao --duration=10m` puis décoder la payload (`iss`=host public, `aud` contient `openbao`, `sub`=SA attendu)

## 3. Exposition via l'ingress public existant (passthrough) et CA

- [ ] 3.1 Vérifier que l'ingress public existant (passthrough) route la découverte et le JWKS vers le Service du control plane (aucun nouvel Ingress à créer) ; les deux URL répondent via HTTPS
- [ ] 3.2 Vérifier que les autres chemins restent protégés par l'authentification native de l'API : une requête non authentifiée hors OIDC/JWKS répond `401`/`403`
- [ ] 3.3 Extraire la CA du proxy du vcluster ESO (qui signe le certificat présenté sur `<eso-api-host>`) dans `vclusterB-ca.pem` et vérifier `openssl verify -CAfile vclusterB-ca.pem <(openssl s_client ...)` ; ce fichier servira à `oidc_discovery_ca_pem`/`jwks_ca_pem`
- [ ] 3.4 Extraire la CA qui signe le certificat HTTPS d'OpenBao et renseigner `eso/openbao-ca-configmap.yaml` (vue par ESO via `caProvider`) ; vérifier que la CA valide bien le certificat servi sur `https://<openbao-host>`

## 4. OpenBao — auth JWT, policies et rôles read/write

- [ ] 4.1 Activer l'auth JWT (`bao auth enable jwt`) et configurer la découverte OIDC avec la CA du vcluster (`bao write auth/jwt/config oidc_discovery_url=https://<eso-api-host> oidc_discovery_ca_pem=@vclusterB-ca.pem`) ; vérifier `bao read auth/jwt/config` (ou variante `jwks_url` + `jwks_ca_pem` + `bound_issuer`)
- [ ] 4.2 Écrire la policy `eso-openbao-read` (read `secret/data/eso/*`, read+list `secret/metadata/eso/*`, aucun droit d'écriture) ; vérifier `bao policy read eso-openbao-read`
- [ ] 4.3 Écrire la policy `eso-openbao-write` (create+read+update `secret/data/eso-push/*`, create+read+update+list `secret/metadata/eso-push/*`, aucun accès à `eso/*`) ; vérifier `bao policy read eso-openbao-write`
- [ ] 4.4 Créer le rôle `eso-openbao-read` (binding `iss`/`aud`/`sub`, `token_policies=eso-openbao-read`) ; vérifier `bao read auth/jwt/role/eso-openbao-read`
- [ ] 4.5 Créer le rôle `eso-openbao-write` (même binding, `token_policies=eso-openbao-write`) ; vérifier `bao read auth/jwt/role/eso-openbao-write`
- [ ] 4.6 Tester le login read avec le jeton de 2.4 : `bao write auth/jwt/login role=eso-openbao-read jwt=$TOKEN` retourne un token avec la policy `eso-openbao-read`
- [ ] 4.7 Tester le login write avec le même jeton : `bao write auth/jwt/login role=eso-openbao-write jwt=$TOKEN` retourne un token avec la policy `eso-openbao-write`

## 5. ESO — CA, deux SecretStore, ExternalSecret et PushSecret

- [ ] 5.1 Vérifier que le chart ESO autorise `create` sur `serviceaccounts/token` pour le SA cible ; si absent, ajouter le RBAC dans le namespace `external-secrets` du vcluster B
- [ ] 5.2 Déployer `eso/openbao-ca-configmap.yaml` (CA d'OpenBao) et vérifier `kubectl -n external-secrets get configmap openbao-ca`
- [ ] 5.3 Déployer `eso/secretstore-openbao.yaml` (Store read, `caProvider` + rôle `eso-openbao-read`) et vérifier `kubectl -n external-secrets get secretstore openbao -o jsonpath='{.status.conditions}'` = `Valid`
- [ ] 5.4 Déployer `eso/secretstore-openbao-push.yaml` (Store write, `caProvider` + rôle `eso-openbao-write`) et vérifier `kubectl -n external-secrets get secretstore openbao-push -o jsonpath='{.status.conditions}'` = `Valid`
- [ ] 5.5 Créer le secret de pull dans OpenBao (`bao kv put secret/eso/app username=demo password=s3cr3t`), déployer `eso/externalsecret-openbao.yaml` et vérifier que le Secret `app-from-openbao` existe et contient `username`/`password`
- [ ] 5.6 Déployer `eso/pushsecret-openbao.yaml` (Secret source factice + PushSecret sur le Store write) et vérifier côté OpenBao que `bao kv get secret/eso-push/app` contient `token`
- [ ] 5.7 Vérifier la rotation pull : supprimer le Secret `app-from-openbao` et confirmer qu'ESO le recrée au prochain `refreshInterval`
- [ ] 5.8 Vérifier la rotation push : modifier le Secret source `app-generated` et confirmer que la valeur distante `secret/eso-push/app` est mise à jour au prochain `refreshInterval`

## 6. Tests négatifs et intégration

- [ ] 6.1 Vérifier qu'un jeton d'un autre ServiceAccount (hors `eso-openbao-auth`) est refusé par les deux rôles (login en erreur)
- [ ] 6.2 Vérifier que le token du rôle read ne peut pas écrire (`secret/data/eso/*` ni `secret/data/eso-push/*`) en `permission denied`
- [ ] 6.3 Vérifier que le token du rôle write ne peut pas lire le préfixe de pull (`secret/data/eso/*`) en `permission denied`
- [ ] 6.4 Vérifier qu'une écriture du rôle write hors `eso-push/*` échoue en `permission denied`
- [ ] 6.5 Vérifier qu'un `PushSecret` branché sur le Store read (`openbao`) échoue et reste non synchronisé
- [ ] 6.6 Vérifier après un upgrade/redémarrage du vcluster B que la découverte JWKS reste servie et que les flux pull et push continuent de fonctionner

## 7. Documentation et livrables

- [ ] 7.1 Vérifier que `vcluster/README.md` (doc JWKS + policies/rôles read/write + CA passthrough + commandes de vérification) correspond aux hosts et préfixes réels
- [ ] 7.2 Vérifier que `eso/README.md` décrit l'ordre d'application (2 Stores → ExternalSecret → PushSecret), les prérequis et la séparation read/write
- [ ] 7.3 Consigner la procédure de rotation des clés de signature du vcluster et la fenêtre de grâce côté OpenBao, et vérifier qu'elle référence les bonnes URLs
- [ ] 7.4 Recenser les fichiers livrés (`vcluster/eso-values.yaml`, `vcluster/README.md`, `eso/openbao-ca-configmap.yaml`, `eso/secretstore-openbao.yaml`, `eso/secretstore-openbao-push.yaml`, `eso/externalsecret-openbao.yaml`, `eso/pushsecret-openbao.yaml`, `eso/README.md`) et vérifier qu'ils sont cohérents avec `design.md`
