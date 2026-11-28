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

### Requirement: Confiance TLS de l'endpoint JWKS (CA custom de l'API k8s)
L'API du vcluster ESO utilisant une CA custom, OpenBao SHALL faire confiance à la CA qui
signe le certificat du proxy du vcluster ESO pour valider l'endpoint JWKS. OpenBao étant
exposé sur une ingress dédiée avec un certificat valide, ESO ne SHALL PAS nécessiter de CA
custom.

#### Scenario: JWKS validé avec la CA custom du vcluster ESO
- **WHEN** OpenBao récupère le JWKS via l'endpoint public signé par la CA custom du vcluster ESO et que cette CA est fournie (`oidc_discovery_ca_pem` ou `jwks_ca_pem`)
- **THEN** la validation TLS et la récupération des clés réussissent

#### Scenario: CA custom du vcluster ESO absente
- **WHEN** OpenBao tente de joindre l'endpoint JWKS sans la CA correspondante
- **THEN** la connexion TLS échoue et aucune clé n'est récupérée

#### Scenario: ESO valide OpenBao sans CA custom
- **WHEN** un `SecretStore` ESO se connecte à OpenBao (ingress dédiée, certificat valide)
- **THEN** la connexion TLS réussit sans `caProvider` ni `caBundle` supplémentaire

### Requirement: Rôles read et write bornés aux ServiceAccounts ESO
OpenBao SHALL exposer deux rôles distincts : `eso-openbao-read`, lié au SA
`eso-openbao-auth` du namespace `eso-read`, et `eso-openbao-write`, lié au SA
`eso-openbao-auth` du namespace `eso-write`. Chaque rôle n'autorise que les jetons dont
`iss` correspond à l'émetteur du vcluster ESO, `aud` contient l'audience convenue, et
`sub` correspond au SA de son namespace ; chaque rôle est attaché à une policy distincte.

#### Scenario: Jeton du SA de eso-read accepté par le rôle read
- **WHEN** le jeton a le bon `iss`, la bonne `aud` et `sub = system:serviceaccount:eso-read:eso-openbao-auth`, présenté au rôle `eso-openbao-read`
- **THEN** OpenBao délivre un token portant la policy `eso-openbao-read`

#### Scenario: Jeton du SA de eso-write accepté par le rôle write
- **WHEN** le jeton a le bon `iss`, la bonne `aud` et `sub = system:serviceaccount:eso-write:eso-openbao-auth`, présenté au rôle `eso-openbao-write`
- **THEN** OpenBao délivre un token portant la policy `eso-openbao-write`

#### Scenario: Jeton croisé entre namespaces refusé
- **WHEN** le jeton de `eso-read` est présenté au rôle `eso-openbao-write`, ou l'inverse
- **THEN** OpenBao refuse l'authentification

#### Scenario: ServiceAccount hors périmètre refusé
- **WHEN** le jeton a un `sub`, une `aud` ou un `iss` différents des valeurs liées aux rôles
- **THEN** OpenBao refuse l'authentification

### Requirement: Policies read et write distinctes
La policy `eso-openbao-read` SHALL n'accorder que la lecture du préfixe de pull, et la
policy `eso-openbao-write` SHALL n'accorder l'écriture que sur un préfixe de push distinct ;
aucune des deux ne SHALL accorder les droits de l'autre.

#### Scenario: Policy read limitée à la lecture du pull
- **WHEN** le token issu du rôle read lit un secret sous `secret/data/eso/*`
- **THEN** la lecture réussit
- **AND** une écriture sur `secret/data/eso/*` ou `secret/data/eso-push/*` est refusée

#### Scenario: Policy write limitée à l'écriture du push
- **WHEN** le token issu du rôle write écrit sous `secret/data/eso-push/*`
- **THEN** l'écriture réussit
- **AND** une lecture sous `secret/data/eso/*` (pull) est refusée

#### Scenario: Écriture hors préfixe de push refusée
- **WHEN** le token issu du rôle write tente une écriture hors de `secret/data/eso-push/*`
- **THEN** OpenBao refuse l'opération en `permission denied`

### Requirement: Deux SecretStore dans deux namespaces
ESO SHALL utiliser un `SecretStore` read dans le namespace `eso-read` (rôle
`eso-openbao-read`, SA local `eso-openbao-auth`) pour les `ExternalSecret`, et un
`SecretStore` write distinct dans le namespace `eso-write` (rôle `eso-openbao-write`, SA
local) pour les `PushSecret` ; aucun des deux Stores ne SHALL disposer des droits de
l'autre.

#### Scenario: ExternalSecret dans eso-read
- **WHEN** un `ExternalSecret` du namespace `eso-read` référence le Store read et un chemin du préfixe de pull
- **THEN** ESO crée/met à jour le Secret Kubernetes cible avec les données lues

#### Scenario: PushSecret dans eso-write
- **WHEN** un `PushSecret` du namespace `eso-write` référence le Store write et une clé source
- **THEN** ESO écrit cette valeur dans OpenBao sous le préfixe de push

#### Scenario: Store read utilisé pour un push refusé
- **WHEN** un `PushSecret` référence le Store read
- **THEN** l'écriture est refusée par OpenBao et ESO signale l'échec de synchronisation

### Requirement: ESO authentifié sans credential statique
ESO SHALL obtenir un jeton ServiceAccount de courte durée via l'API `TokenRequest` de son
propre vcluster et l'utiliser pour s'authentifier sur OpenBao, sans stocker de token ou
d'identifiant applicatif longue durée.

#### Scenario: Jeton court projeté
- **WHEN** un `SecretStore` ESO s'authentifie sur OpenBao
- **THEN** ESO utilise un jeton projeté avec l'audience convenue et une durée de vie bornée

### Requirement: Exposition via l'ingress public existant de l'API
L'endpoint OIDC/JWKS SHALL être servi par l'ingress public existant de l'API du vcluster
ESO (TLS passthrough), dont le host public correspond à l'`iss` des jetons ; l'ingress
transmet tous les chemins, et les chemins autres que la découverte et le JWKS restent
protégés par l'authentification native de l'API Kubernetes.

#### Scenario: Découverte et JWKS joignables publiquement
- **WHEN** un client interroge `https://<eso-api-host>/.well-known/openid-configuration`
  ou `https://<eso-api-host>/openid/v1/jwks`
- **THEN** l'ingress public existant sert ces endpoints sans authentification préalable

#### Scenario: Chemin API non authentifié refusé
- **WHEN** une requête non authentifiée cible un autre chemin de l'API sur ce host
- **THEN** l'API Kubernetes répond `401`/`403` et aucun accès n'est accordé
