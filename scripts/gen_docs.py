#!/usr/bin/env python3
"""Assemble les artefacts OpenSpec, livrables et diagrammes dans docs/ pour MkDocs.

Les fichiers Markdown sont copiés avec leur structure ; le diagramme HTML autonome est
copié comme asset et exposé par une page dédiée (iframe + lien plein écran).
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
CHANGE = ROOT / "openspec" / "changes" / "eso-openbao-k8s-auth"
CHANGE_REL = Path("openspec") / "changes" / "eso-openbao-k8s-auth"
DIAGRAMS = CHANGE / "diagrams"


def copy_markdown(src: Path, dst: Path) -> None:
    if not src.is_dir():
        raise SystemExit(f"Répertoire source introuvable : {src}")
    dst.mkdir(parents=True, exist_ok=True)
    for path in src.rglob("*.md"):
        target = dst / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def copy_diagrams() -> None:
    if not DIAGRAMS.is_dir():
        return
    # La page du diagramme a sa propre entrée de nav : ne pas dupliquer son index
    # sous openspec/changes/.../diagrams/.
    shutil.rmtree(DOCS / CHANGE_REL / "diagrams", ignore_errors=True)
    out = DOCS / "diagrams"
    out.mkdir(parents=True, exist_ok=True)
    for path in DIAGRAMS.iterdir():
        if not path.is_file() or path.name == "index.md":
            continue
        if path.suffix == ".html" or path.name.endswith(".architecture.json"):
            shutil.copy2(path, out / path.name)
    index = DIAGRAMS / "index.md"
    if index.exists():
        shutil.copy2(index, DOCS / "diagramme.md")


def main() -> None:
    if DOCS.exists():
        shutil.rmtree(DOCS)
    DOCS.mkdir()

    copy_markdown(CHANGE, DOCS / CHANGE_REL)
    copy_diagrams()

    for name in ("vcluster", "eso", "openbao"):
        copy_markdown(ROOT / name, DOCS / name)

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = (
        "\n## Documentation publiée\n\n"
        f"- [Proposition]({CHANGE_REL.as_posix()}/proposal.md)\n"
        f"- [Spécification]({(CHANGE_REL / 'specs/secrets/eso-openbao-auth/spec.md').as_posix()})\n"
        f"- [Design]({CHANGE_REL.as_posix()}/design.md)\n"
        f"- [Tâches]({CHANGE_REL.as_posix()}/tasks.md)\n"
        "- [Diagramme](diagramme.md)\n"
        "- [Livrable vCluster](vcluster/README.md)\n"
        "- [Livrable OpenBao (Crossplane)](openbao/README.md)\n"
        "- [Livrable ESO](eso/README.md)\n"
    )
    (DOCS / "index.md").write_text(readme + links, encoding="utf-8")


if __name__ == "__main__":
    main()
