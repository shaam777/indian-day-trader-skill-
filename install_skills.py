"""Install india-day-trader-skill into local or global agent skill directories."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def copy_tree_clean(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main() -> None:
    parser = argparse.ArgumentParser(description="Install india-day-trader-skill skills.")
    parser.add_argument(
        "--scope",
        default="local",
        choices=["local", "workspace", "global", "all"],
        help="Where to install: 'local' (inside repo .agents/skills), 'workspace' (parent ../.agents/skills), 'global' (~/.gemini & ~/.claude), or 'all'.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show target paths without modifying files.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent
    workspace_root = repo_root.parent
    home = Path.home()
    skills = sorted(p for p in (repo_root / "skills").iterdir() if p.is_dir() and p.name.startswith("in-trader-"))

    targets: list[Path] = []
    shared_targets: list[Path] = []
    copy_user_cfg = False

    if args.scope == "local":
        targets.append(repo_root / ".agents" / "skills")
        shared_targets.append(repo_root / ".agents" / "shared" / "india_trader")
    elif args.scope == "workspace":
        targets.append(workspace_root / ".agents" / "skills")
        shared_targets.append(workspace_root / ".agents" / "shared" / "india_trader")
    elif args.scope == "global":
        targets.extend([home / ".gemini" / "config" / "skills", home / ".claude" / "skills"])
        shared_targets.append(home / ".india-trader" / "shared" / "india_trader")
        copy_user_cfg = True
    elif args.scope == "all":
        targets.extend([
            workspace_root / ".agents" / "skills",
            home / ".gemini" / "config" / "skills",
            home / ".claude" / "skills",
        ])
        shared_targets.extend([
            workspace_root / ".agents" / "shared" / "india_trader",
            home / ".india-trader" / "shared" / "india_trader",
        ])
        copy_user_cfg = True

    if args.dry_run:
        print("Dry run — no files modified.")
        for st in shared_targets:
            print("Would sync shared core ->", st)
        for t in targets:
            print(f"Would install {len(skills)} skills -> {t}")
        return

    for st in shared_targets:
        st.parent.mkdir(parents=True, exist_ok=True)
        copy_tree_clean(repo_root / "shared" / "india_trader", st)
        print("Installed shared core to:", st)

    if copy_user_cfg:
        user_cfg = home / ".india-trader" / "config.json"
        user_cfg.parent.mkdir(parents=True, exist_ok=True)
        if not user_cfg.exists():
            shutil.copy2(repo_root / "config.example.json", user_cfg)
        print("User config path:", user_cfg)

    for target_root in targets:
        target_root.mkdir(parents=True, exist_ok=True)
        for skill_dir in skills:
            copy_tree_clean(skill_dir, target_root / skill_dir.name)
        print(f"Installed {len(skills)} skills -> {target_root}")


if __name__ == "__main__":
    main()
