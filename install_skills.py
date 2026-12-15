"""Install india-day-trader-skill into workspace .agents/skills and global skill folders."""

from __future__ import annotations

import shutil
from pathlib import Path


def copy_tree_clean(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main() -> None:
    repo_root = Path(__file__).resolve().parent
    workspace_root = repo_root.parent
    home = Path.home()

    # 1. Install shared library + default config in ~/.india-trader/ and workspace .agents/shared/
    india_trader_home = home / ".india-trader"
    india_trader_home.mkdir(parents=True, exist_ok=True)
    copy_tree_clean(repo_root / "shared" / "india_trader", india_trader_home / "shared" / "india_trader")
    copy_tree_clean(repo_root / "shared" / "india_trader", workspace_root / ".agents" / "shared" / "india_trader")

    user_cfg = india_trader_home / "config.json"
    if not user_cfg.exists():
        shutil.copy2(repo_root / "config.example.json", user_cfg)

    # 2. Install all 11 skills into workspace, Antigravity global config, and Claude global skills
    targets = [
        workspace_root / ".agents" / "skills",
        home / ".gemini" / "config" / "skills",
        home / ".claude" / "skills",
    ]
    skills = sorted(p for p in (repo_root / "skills").iterdir() if p.is_dir() and p.name.startswith("in-trader-"))

    installed_summary: dict[str, int] = {}
    for target_root in targets:
        target_root.mkdir(parents=True, exist_ok=True)
        for skill_dir in skills:
            copy_tree_clean(skill_dir, target_root / skill_dir.name)
        installed_summary[str(target_root)] = len(skills)

    print("Installed shared core to:", india_trader_home / "shared" / "india_trader")
    print("User config path:", user_cfg)
    for loc, count in installed_summary.items():
        print(f"Installed {count} skills -> {loc}")


if __name__ == "__main__":
    main()
