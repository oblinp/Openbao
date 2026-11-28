# Tasks

## 1. Paramètres et prérequis

- [ ] 1.1 Relever le nom du vcluster ESO (release), son namespace hôte et le nom de son Service (= nom de release) ; vérifier avec `kubectl -n <ns> get svc` que le Service expose 443→8443
- [ ] 1.2 Relever le host public existant de l'API du vcluster ESO (ingress public) et son mode TLS (terminaison publique ou passthrough) ; vérifier `kubectl get ingress -n <ns>` et `curl -sI https://<eso-api-host>/`
- [ ] 1.3 Confirmer la distro du vcluster v0.35 (`k8s` par défaut ou `k3s`) ; si `k3s`, adapter l'emplacement des `extraArgs` dans `vcluster/eso-values.yaml`
- [ ] 1.4 Renseigner les hosts réels (`<eso-api-host>`, `<openbao-host>`), le mount KV et les préfixes (défaut `secret/` + `eso/` pull + `eso-push/` push), puis vérifier que ces valeurs remplacent tous les placeholders de `vcluster/eso-values.yaml`, `vcluster/README.md` et `eso/*.yaml`

## 2. vCluster ESO — émetteur OIDC/JWKS

- [ ] 2.1 Vérifier l'émetteur actuel : `kubectl --kubeconfig <B> get --raw /.well-known/openid-configuration | jq '{issuer,jwks_uri}'` ; s'il diffère de `https://<eso-api-host>`, appliquer `vcluster/eso-values.yaml` (issuer aligné + `api-audiences` + `proxy.extraSANs`) et vérifier le redémarrage (`kubectl -n <ns> rollout status statefulset/<release>`)
- [ ] 2.2 Vérifier la découverte OIDC via l'ingress public existant : `curl -s https://<eso-api-host>/.well-known/openid-configuration | jq '{issuer,jwks_uri}'` renvoie l'issuer public et le `jwks_uri` attendus
- [ ] 2.3 Vérifier le JWKS via l'ingress public : `curl -s https://<eso-api-host>/openid/v1/jwks | jq '.keys[].kid'` renvoie au moins une clé
- [ ] 2.4 Générer un jeton de test et vérifier ses claims : `kubectl --kubeconfig <B> -n external-secrets create token eso-openbao-auth --audience=openbao --duration=10m` puis décoder la payload (`iss`=host public, `aud` contient `openbao`, `sub`=SA attendu)

## 3. Exposition via l'ingress public existant

- [ ] 3.1 Vérifier que l'ingress public existant route bien la découverte et le JWKS vers le Service du control plane (aucun nouvel Ingress à créer) ; les deux URL répondent 200 en HTTPS
- [ ] 3.2 Vérifier que les autres chemins restent protégés par l'authentification native de l'API : une requête non authentifiée hors OIDC/JWKS répond `401`/`403`
- [ ] 3.3 Valider la confiance TLS côté OpenBao : CA publique (rien à configurer) ou, en passthrough/CA interne, préparer `jwks_ca_pem` avec le certificat du proxy vcluster

## 4. OpenBao — validation JWT/JWKS, policy et rôle

- [ ] 4.1 Activer l'auth JWT (`bao auth enable jwt`) et configurer la découverte OIDC (`bao write auth/jwt/config oidc_discovery_url=https://<eso-api-host>`) ; vérifier `bao read auth/jwt/config` (ou variante `jwks_url` + `bound_issuer`)
- [ ] 4.2 Écrire la policy `eso-openbao-kv` (pull : read `secret/data/eso/*`, read+list `secret/metadata/eso/*` ; push : create+read+update `secret/data/eso-push/*`, create+read+update+list `secret/metadata/eso-push/*`) ; vérifier `bao policy read eso-openbao-kv`
- [ ] 4.3 Créer le rôle `eso-openbao` borné à `bound_issuer`, `bound_audiences=openbao` et `bound_claims.sub` ; vérifier `bao read auth/jwt/role/eso-openbao`
- [ ] 4.4 Tester le login direct avec le jeton de 2.4 : `bao write auth/jwt/login role=eso-openbao jwt=$TOKEN` retourne un `client_token` avec la policy `eso-openbao-kv`

## 5. ESO — SecretStore, ExternalSecret et PushSecret

- [ ] 5.1 Vérifier que le chart ESO autorise `create` sur `serviceaccounts/token` pour le SA cible ; si absent, ajouter le RBAC dans le namespace `external-secrets` du vcluster B
- [ ] 5.2 Déployer `eso/secretstore-openbao.yaml` et vérifier `kubectl -n external-secrets get secretstore openbao -o jsonpath='{.status.conditions}'` = `Valid`
- [ ] 5.3 Créer le secret de pull dans OpenBao (`bao kv put secret/eso/app username=demo password=s3cr3t`), déployer `eso/externalsecret-openbao.yaml` et vérifier que le Secret `app-from-openbao` existe et contient `username`/`password`
- [ ] 5.4 Déployer `eso/pushsecret-openbao.yaml` (Secret source factice + PushSecret) et vérifier côté OpenBao que `bao kv get secret/eso-push/app` contient `token`
- [ ] 5.5 Vérifier la rotation pull : supprimer le Secret `app-from-openbao` et confirmer qu'ESO le recrée au prochain `refreshInterval`
- [ ] 5.6 Vérifier la rotation push : modifier le Secret source `app-generated` et confirmer que la valeur distante `secret/eso-push/app` est mise à jour au prochain `refreshInterval`

## 6. Tests négatifs et intégration

- [ ] 6.1 Vérifier qu'un jeton d'un autre ServiceAccount (hors `eso-openbao-auth`) est refusé par le rôle (login en erreur)
- [ ] 6.2 Vérifier qu'une lecture hors préfixe pull (`secret/data/<autre>`) avec le token OpenBao échoue en `permission denied`
- [ ] 6.3 Vérifier qu'une écriture sous le préfixe de pull (`secret/data/eso/...`) ou tout autre chemin hors `eso-push/` échoue en `permission denied`
- [ ] 6.4 Vérifier qu'un `PushSecret` ciblant un chemin hors `eso-push/` reste non synchronisé et qu'OpenBao refuse l'écriture
- [ ] 6.5 Vérifier après un upgrade/redémarrage du vcluster B que la découverte JWKS reste servie et que les flux pull et push continuent de fonctionner

## 7. Documentation et livrables

- [ ] 7.1 Vérifier que `vcluster/README.md` (doc JWKS : URLs via `<eso-api-host>`, claims, policy pull/push, commandes de vérification) correspond aux hosts et préfixes réels
- [ ] 7.2 Vérifier que `eso/README.md` décrit correctement l'ordre d'application (Store → ExternalSecret → PushSecret), les prérequis et le périmètre d'accès
- [ ] 7.3 Consigner la procédure de rotation des clés de signature du vcluster et la fenêtre de grâce côté OpenBao, et vérifier qu'elle référence les bonnes URLs
- [ ] 7.4 Recenser les fichiers livrés (`vcluster/eso-values.yaml`, `vcluster/README.md`, `eso/secretstore-openbao.yaml`, `eso/externalsecret-openbao.yaml`, `eso/pushsecret-openbao.yaml`, `eso/README.md`) et vérifier qu'ils sont cohérents avec `design.md`
