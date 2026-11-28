# Diagramme — Architecture ESO → OpenBao

Vue composants de l'authentification de l'External Secrets Operator (ESO) vers OpenBao à
partir de l'identité Kubernetes (JWT/OIDC + JWKS), avec les Stores et policies read/write
séparés.

<iframe src="../diagrams/eso-openbao.html" title="Architecture ESO → OpenBao" loading="lazy" style="width:100%;height:82vh;border:1px solid rgba(128,128,128,.35);border-radius:10px;background:#0b1020;"></iframe>

<p>
  <a href="../diagrams/eso-openbao.html" target="_blank" rel="noopener">Ouvrir le diagramme en plein écran</a>
  · <a href="../diagrams/eso-openbao.architecture.json" target="_blank" rel="noopener">Source JSON</a>
</p>

Le fichier HTML est autonome (hors-ligne). La source JSON permet de régénérer le diagramme
avec Archify (`archify finalize architecture …`).
