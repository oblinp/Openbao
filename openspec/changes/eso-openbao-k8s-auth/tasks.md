# Tasks

## 1. Paramètres et prérequis

- [ ] 1.1 Relever le nom du vcluster ESO (release), son namespace hôte et le nom de son Service (= nom de release) ; vérifier avec `kubectl -n <ns> get svc` que le Service expose 443→8443
- [ ] 1.2 Confirmer que l'ingress public de l'API du vcluster ESO est en TLS passthrough et relever le host public ; vérifier `kubectl get ingress -n <ns>` et `curl -skI https://<eso-api-host>/`
- [ ] 1.3 Confirmer la distro du vcluster v0.35 (`k8s` par défaut ou `k3s`) ; si `k3s`, adapter l'emplacement des `extraArgs` dans `vcluster/eso-values.yaml`
- [ ] 1.4 Renseigner les hosts réels (`<eso-api-host>`, `<openbao-host>`), le mount KV et les préfixes (défaut `secret/` + `eso/` pull + `eso-push/` push), puis vérifier que ces valeurs remplacent tous les placeholders de `vcluster/eso-values.yaml`, `vcluster/README.md`, `eso/read/*.yaml` et `eso/write/*.yaml`
- [ ] 1.5 Confirmer les deux namespaces ESO (`eso-read`, `eso-write`) et le nom de SA commun (`eso-openbao-auth`, un par namespace) ; vérifier qu'ils sont absents ou sans conflit (`kubectl get ns eso-read eso-write`)

## 2. vCluster ESO — émetteur OIDC/JWKS

- [ ] 2.1 Vérifier l'émetteur actuel : `kubectl --kubeconfig <B> get --raw /.well-known/openid-configuration | jq '{issuer,jwks_uri}'` ; s'il diffère de `https://<eso-api-host>`, appliquer `vcluster/eso-values.yaml` (issuer aligné + `api-audiences` + `proxy.extraSANs`) et vérifier le redémarrage (`kubectl -n <ns> rollout status statefulset/<release>`)
- [ ] 2.2 Vérifier la découverte OIDC via l'ingress public existant : `curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer,jwks_uri}'` renvoie l'issuer public et le `jwks_uri` attendus
- [ ] 2.3 Vérifier le JWKS via l'ingress public : `curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'` renvoie au moins une clé
- [ ] 2.4 Générer un jeton dans chaque namespace (`kubectl --kubeconfig <B> -n eso-read|eso-write create token eso-openbao-auth --audience=openbao --duration=10m`) et vérifier les claims : `iss` = host public, `aud` contient `openbao`, `sub` = `system:serviceaccount:<ns>:eso-openbao-auth`

## 3. Exposition via l'ingress public existant (passthrough) et CA

- [ ] 3.1 Vérifier que l'ingress public existant (passthrough) route la découverte et le JWKS vers le Service du control plane (aucun nouvel Ingress à créer) ; les deux URL répondent via HTTPS
- [ ] 3.2 Vérifier que les autres chemins restent protégés par l'authentification native de l'API : une requête non authentifiée hors OIDC/JWKS répond `401`/`403`
- [ ] 3.3 Extraire la CA custom du proxy du vcluster ESO (qui signe le certificat présenté sur `<eso-api-host>`) dans `vclusterB-ca.pem` et vérifier `openssl verify -CAfile vclusterB-ca.pem <(openssl s_client ...)` ; ce fichier servira à `oidc_discovery_ca_pem`/`jwks_ca_pem`
- [ ] 3.4 Vérifier que le certificat d'OpenBao est valide (CA publique) depuis le vcluster ESO (`curl -sI https://<openbao-host>/`) : aucune CA custom (`caProvider`/`caBundle`) n'est nécessaire côté ESO

## 4. OpenBao — auth JWT, policies et rôles read/write

- [ ] 4.1 Activer l'auth JWT (`bao auth enable jwt`) et configurer la découverte OIDC avec la CA du vcluster (`bao write auth/jwt/config oidc_discovery_url=https://<eso-api-host> oidc_discovery_ca_pem=@vclusterB-ca.pem`) ; vérifier `bao read auth/jwt/config` (ou variante `jwks_url` + `jwks_ca_pem` + `bound_issuer`)
- [ ] 4.2 Écrire la policy `eso-openbao-read` (read `secret/data/eso/*`, read+list `secret/metadata/eso/*`, aucun droit d'écriture) ; vérifier `bao policy read eso-openbao-read`
- [ ] 4.3 Écrire la policy `eso-openbao-write` (create+read+update `secret/data/eso-push/*`, create+read+update+list `secret/metadata/eso-push/*`, aucun accès à `eso/*`) ; vérifier `bao policy read eso-openbao-write`
- [ ] 4.4 Créer le rôle `eso-openbao-read` avec `bound_claims.sub=system:serviceaccount:eso-read:eso-openbao-auth` et `token_policies=eso-openbao-read` ; vérifier `bao read auth/jwt/role/eso-openbao-read`
- [ ] 4.5 Créer le rôle `eso-openbao-write` avec `bound_claims.sub=system:serviceaccount:eso-write:eso-openbao-auth` et `token_policies=eso-openbao-write` ; vérifier `bao read auth/jwt/role/eso-openbao-write`
- [ ] 4.6 Tester le login read avec le jeton de `eso-read` : `bao write auth/jwt/login role=eso-openbao-read jwt=$TOKEN_READ` retourne un token avec la policy `eso-openbao-read`
- [ ] 4.7 Tester le login write avec le jeton de `eso-write` : `bao write auth/jwt/login role=eso-openbao-write jwt=$TOKEN_WRITE` retourne un token avec la policy `eso-openbao-write`
- [ ] 4.8 Tester le croisement : le jeton de `eso-read` présenté au rôle `eso-openbao-write` (et l'inverse) est refusé

## 5. ESO — deux namespaces, deux SecretStore, ExternalSecret et PushSecret

- [ ] 5.1 Vérifier que le contrôleur ESO (`external-secrets`) peut créer des jetons pour les SAs de `eso-read` et `eso-write` (`serviceaccounts/token` en `create`) ; si absent, ajouter le RBAC cross-namespace
- [ ] 5.2 Déployer `eso/read/namespace.yaml` + `eso/read/serviceaccount.yaml` et `eso/write/namespace.yaml` + `eso/write/serviceaccount.yaml` ; vérifier `kubectl get ns eso-read eso-write` et les deux SA `eso-openbao-auth`
- [ ] 5.3 Déployer `eso/read/secretstore.yaml` (Store read, rôle `eso-openbao-read`, sans CA custom) et vérifier `kubectl -n eso-read get secretstore openbao -o jsonpath='{.status.conditions}'` = `Valid`
- [ ] 5.4 Déployer `eso/write/secretstore.yaml` (Store write, rôle `eso-openbao-write`, sans CA custom) et vérifier `kubectl -n eso-write get secretstore openbao-push -o jsonpath='{.status.conditions}'` = `Valid`
- [ ] 5.5 Créer le secret de pull dans OpenBao (`bao kv put secret/eso/app username=demo password=s3cr3t`), déployer `eso/read/externalsecret.yaml` et vérifier que le Secret `app-from-openbao` existe dans `eso-read` et contient `username`/`password`
- [ ] 5.6 Déployer `eso/write/pushsecret.yaml` (Secret source factice + PushSecret dans `eso-write`) et vérifier côté OpenBao que `bao kv get secret/eso-push/app` contient `token`
- [ ] 5.7 Vérifier la rotation pull : supprimer le Secret `app-from-openbao` dans `eso-read` et confirmer qu'ESO le recrée au prochain `refreshInterval`
- [ ] 5.8 Vérifier la rotation push : modifier le Secret source `app-generated` dans `eso-write` et confirmer que la valeur distante `secret/eso-push/app` est mise à jour au prochain `refreshInterval`

## 6. Tests négatifs et intégration

- [ ] 6.1 Vérifier qu'un jeton d'un autre ServiceAccount (hors `eso-openbao-auth`) est refusé par les deux rôles (login en erreur)
- [ ] 6.2 Vérifier que le token du rôle read ne peut pas écrire (`secret/data/eso/*` ni `secret/data/eso-push/*`) en `permission denied`
- [ ] 6.3 Vérifier que le token du rôle write ne peut pas lire le préfixe de pull (`secret/data/eso/*`) en `permission denied`
- [ ] 6.4 Vérifier qu'une écriture du rôle write hors `eso-push/*` échoue en `permission denied`
- [ ] 6.5 Vérifier qu'un `PushSecret` branché sur le Store read (`openbao` dans `eso-read`) échoue et reste non synchronisé
- [ ] 6.6 Vérifier qu'un Store de `eso-write` ne peut pas utiliser le SA/rôle de `eso-read` (et inversement) : le `sub` croisé est refusé par OpenBao
- [ ] 6.7 Vérifier après un upgrade/redémarrage du vcluster B que la découverte JWKS reste servie et que les flux pull et push continuent de fonctionner

## 7. Documentation et livrables

- [ ] 7.1 Vérifier que `vcluster/README.md` (doc JWKS + policies/rôles read/write + `sub` par namespace + CA custom de l'API k8s) correspond aux hosts et préfixes réels
- [ ] 7.2 Vérifier que `eso/README.md` décrit les deux namespaces, l'ordre d'application (namespaces/SAs → 2 Stores → ExternalSecret → PushSecret) et la séparation read/write
- [ ] 7.3 Consigner la procédure de rotation des clés de signature du vcluster et la fenêtre de grâce côté OpenBao, et vérifier qu'elle référence les bonnes URLs
- [ ] 7.4 Recenser les fichiers livrés (`vcluster/eso-values.yaml`, `vcluster/README.md`, `eso/README.md`, `eso/read/{namespace,serviceaccount,secretstore,externalsecret}.yaml`, `eso/write/{namespace,serviceaccount,secretstore,pushsecret}.yaml`) et vérifier qu'ils sont cohérents avec `design.md`
