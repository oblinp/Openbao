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
- **THEN** OpenBao délivre un token portant la policy `eso-openbao-kv`

#### Scenario: ServiceAccount hors périmètre refusé
- **WHEN** le jeton a un `sub`, une `aud` ou un `iss` différents des valeurs liées au rôle
- **THEN** OpenBao refuse l'authentification

### Requirement: Accès KV pull/push au moindre privilège
La policy associée au rôle SHALL accorder la lecture seule sur un préfixe de pull, et
l'écriture (`create`, `read`, `update`) uniquement sur un préfixe de push distinct, sans
aucun autre accès sur le mount KV v2.

#### Scenario: Lecture du préfixe de pull autorisée
- **WHEN** le token OpenBao lit un secret sous le préfixe de pull (p. ex. `secret/data/eso/*`)
- **THEN** la lecture réussit

#### Scenario: Écriture du préfixe de push autorisée
- **WHEN** le token OpenBao écrit un secret sous le préfixe de push (p. ex. `secret/data/eso-push/*`)
- **THEN** l'écriture réussit

#### Scenario: Écriture hors préfixe de push refusée
- **WHEN** le token tente une écriture sous le préfixe de pull ou tout autre chemin
- **THEN** OpenBao refuse l'opération en `permission denied`

### Requirement: Pull et push via le SecretStore OpenBao
ESO SHALL utiliser un `SecretStore` ciblant OpenBao pour deux flux : un `ExternalSecret`
qui matérialise dans Kubernetes un secret lu sous le préfixe de pull, et un `PushSecret`
qui écrit un Secret Kubernetes vers le préfixe de push.

#### Scenario: ExternalSecret synchronise un secret de pull
- **WHEN** un `ExternalSecret` référence le `SecretStore` OpenBao et un chemin du préfixe de pull
- **THEN** ESO crée/met à jour le Secret Kubernetes cible avec les données lues

#### Scenario: PushSecret pousse vers le préfixe de push
- **WHEN** un `PushSecret` référence le `SecretStore` OpenBao et une clé source
- **THEN** ESO écrit cette valeur dans OpenBao sous le préfixe de push

#### Scenario: Push hors préfixe autorisé échoue
- **WHEN** un `PushSecret` cible un chemin hors du préfixe de push autorisé
- **THEN** l'écriture est refusée par OpenBao et ESO signale l'échec de synchronisation

### Requirement: ESO authentifié sans credential statique
ESO SHALL obtenir un jeton ServiceAccount de courte durée via l'API `TokenRequest` de son
propre vcluster et l'utiliser pour s'authentifier sur OpenBao, sans stocker de token ou
d'identifiant applicatif longue durée.

#### Scenario: Jeton court projeté
- **WHEN** le `SecretStore` ESO s'authentifie sur OpenBao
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
