"""Synthetic Tutor inputs for tests; never read private learning checkpoints."""
from pathlib import Path
import shutil

import study


def tutor_fixture(root):
    root = Path(root).resolve()
    project = Path(__file__).resolve().parent.parent
    # Exercise real source references against tracked code, not private documents.
    for name in study._SOURCE_FILES:
        source = project / name
        if source.is_file():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    files = {
        "docs/tutor/modules/D1/main.md": "# D1 fixture\n| 状态 | 测试 |\n",
        "docs/tutor/ROLE.md": "Synthetic test tutor: explain source and ask one question.\n",
        "docs/learning/LEARNING_PATH.md": "# Synthetic learning path\n",
        "docs/learning/SKILL_MATRIX.md": "# Synthetic baseline (unassessed)\n",
    }
    ids = sorted({n for s in study._DEFAULT_ROADMAP["stages"] for n in s["node_ids"]})
    files["docs/learning/TECH_TREE.md"] = "## 计算机基础\n" + "\n".join(
        f"### {nid} · Fixture {nid}\nTest concept.\n- 代码 store.py:1-5\n"
        for nid in ids)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root
