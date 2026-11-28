# Spec Delta

## Purpose

Permettre à l'External Secrets Operator (ESO) d'un vcluster distinct de s'authentifier
auprès d'OpenBao à partir de l'identité Kubernetes de son ServiceAccount, via un endpoint
OIDC/JWKS, sans credential statique inter-cluster ni appel TokenReview cross-cluster.

## ADDED Requirements

### Requirement: Identité Kubernetes publiée via OIDC/JWKS
Le vcluster qui héberge ESO (vcluster v0.35) SHALL exposer un émetteur OIDC stable dont
l'`iss` des jetons ServiceAccount correspond à un host public dédié, et SHALL publier
`/.well-known/openid-configuration` ainsi que `/openid/v1/jwks` sur ce host.

#### Scenario: Découverte OIDC accessible
- **WHEN** un client interroge `https://<eso-api-host>/.well-known/openid-configuration`
- **THEN** la réponse contient `issuer` égal à `https://<eso-api-host>` et `jwks_uri` égal à
  `https://<eso-api-host>/openid/v1/jwks`

#### Scenario: Jeton SA porte l'émetteur public
- **WHEN** un jeton est émis pour un ServiceAccount du vcluster ESO
- **THEN** son claim `iss` vaut exactement `https://<eso-api-host>`

### Requirement: Validation OpenBao par JWKS sans TokenReview
OpenBao SHALL valider la signature des jetons ESO avec la méthode d'authentification
JWT/OIDC en récupérant les clés publiques via l'endpoint JWKS du vcluster ESO, sans
effectuer d'appel `TokenReview` vers l'API du vcluster ESO.

#### Scenario: Login JWT accepté
- **WHEN** ESO présente un jeton signé par le vcluster ESO à `auth/jwt/login` avec le rôle attendu
- **THEN** OpenBao vérifie la signature via JWKS et retourne un token OpenBao

#### Scenario: Signature invalide rejetée
- **WHEN** un jeton dont la signature ne correspond à aucune clé JWKS est présenté
- **THEN** OpenBao refuse l'authentification

### Requirement: Rôle borné au ServiceAccount ESO
OpenBao SHALL n'autoriser, via le rôle dédié, que les jetons dont `iss` correspond à
l'émetteur du vcluster ESO, `aud` contient l'audience convenue, et `sub` correspond au
ServiceAccount `external-secrets/eso-openbao-auth`.

#### Scenario: ServiceAccount attendu autorisé
- **WHEN** le jeton a pour `sub` `system:serviceaccount:external-secrets:eso-openbao-auth`,
  la bonne `aud` et le bon `iss`
- **THEN** OpenBao délivre un token portant la policy `eso-openbao-read`

#### Scenario: ServiceAccount hors périmètre refusé
- **WHEN** le jeton a un `sub`, une `aud` ou un `iss` différents des valeurs liées au rôle
- **THEN** OpenBao refuse l'authentification

### Requirement: Accès KV au moindre privilège
La policy associée au rôle SHALL n'accorder que la lecture (et le list du metadata) sur un
préfixe KV v2 dédié, et aucun accès en écriture ni sur le reste du mount.

#### Scenario: Lecture dans le périmètre autorisée
- **WHEN** le token OpenBao lit un secret sous le préfixe autorisé
- **THEN** la lecture réussit

#### Scenario: Écriture ou hors périmètre refusé
- **WHEN** le token tente une écriture ou lit un chemin hors du préfixe autorisé
- **THEN** OpenBao refuse l'opération en `permission denied`

### Requirement: ESO authentifié sans credential statique
ESO SHALL obtenir un jeton ServiceAccount de courte durée via l'API `TokenRequest` de son
propre vcluster et l'utiliser pour s'authentifier sur OpenBao, sans stocker de token ou
d'identifiant applicatif longue durée.

#### Scenario: Jeton court projeté
- **WHEN** le `ClusterSecretStore` ESO s'authentifie sur OpenBao
- **THEN** ESO utilise un jeton projeté avec l'audience convenue et une durée de vie bornée

### Requirement: Exposition via l'ingress public existant de l'API
L'endpoint OIDC/JWKS SHALL être servi par l'ingress public existant de l'API du vcluster
ESO, dont le host public correspond à l'`iss` des jetons ; les chemins autres que la
découverte et le JWKS restent protégés par l'authentification native de l'API Kubernetes.

#### Scenario: Découverte et JWKS joignables publiquement
- **WHEN** un client interroge `https://<eso-api-host>/.well-known/openid-configuration`
  ou `https://<eso-api-host>/openid/v1/jwks`
- **THEN** l'ingress public existant sert ces endpoints sans authentification préalable

#### Scenario: Chemin API non authentifié refusé
- **WHEN** une requête non authentifiée cible un autre chemin de l'API sur ce host
- **THEN** l'API Kubernetes répond `401`/`403` et aucun accès n'est accordé
