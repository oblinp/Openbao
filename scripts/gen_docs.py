#!/usr/bin/env python3
"""Assemble les artefacts OpenSpec et livrables dans docs/ pour MkDocs.

Seuls les fichiers Markdown sont copiés (structure préservée), afin que la
documentation publiée reflète les artefacts de la change sans duplication manuelle.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
CHANGE = ROOT / "openspec" / "changes" / "eso-openbao-k8s-auth"
CHANGE_REL = Path("openspec") / "changes" / "eso-openbao-k8s-auth"


def copy_markdown(src: Path, dst: Path) -> None:
    if not src.is_dir():
        raise SystemExit(f"Répertoire source introuvable : {src}")
    dst.mkdir(parents=True, exist_ok=True)
    for path in src.rglob("*.md"):
        target = dst / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def main() -> None:
    if DOCS.exists():
        shutil.rmtree(DOCS)
    DOCS.mkdir()

    copy_markdown(CHANGE, DOCS / CHANGE_REL)

    for name in ("vcluster", "eso"):
        copy_markdown(ROOT / name, DOCS / name)

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = (
        "\n## Documentation publiée\n\n"
        f"- [Proposition]({CHANGE_REL.as_posix()}/proposal.md)\n"
        f"- [Spécification]({(CHANGE_REL / 'specs/secrets/eso-openbao-auth/spec.md').as_posix()})\n"
        f"- [Design]({CHANGE_REL.as_posix()}/design.md)\n"
        f"- [Tâches]({CHANGE_REL.as_posix()}/tasks.md)\n"
        "- [Livrable vCluster](vcluster/README.md)\n"
        "- [Livrable ESO](eso/README.md)\n"
    )
    (DOCS / "index.md").write_text(readme + links, encoding="utf-8")


if __name__ == "__main__":
    main()
