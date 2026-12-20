"""Download the handbook pages listed in config/handbook_pages.yaml into data/handbook/.

Pages are fetched at setup time instead of being stored in this repo. Each file keeps
its public URL on the first line so answers can cite it.
"""
from pathlib import Path

import httpx
import yaml

SOURCE_PREFIX = "<!-- source: "


def page_url(site_base: str, repo_path: str) -> str:
    """content/handbook/finance/expenses.md -> https://handbook.gitlab.com/handbook/finance/expenses/"""
    rel = repo_path.removeprefix("content/").removesuffix(".md")
    rel = rel.removesuffix("/_index").removesuffix("_index")
    return site_base.rstrip("/") + "/" + rel.strip("/") + "/"


def local_name(repo_path: str) -> str:
    rel = repo_path.removeprefix("content/handbook/").removesuffix(".md")
    return rel.replace("/_index", "").replace("/", "__") + ".md"


def fetch(pages_config: str, out_dir: str) -> int:
    cfg = yaml.safe_load(Path(pages_config).read_text())
    count = 0
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for folder, paths in cfg["folders"].items():
            target = Path(out_dir) / folder
            target.mkdir(parents=True, exist_ok=True)
            for repo_path in paths:
                resp = client.get(cfg["raw_base"] + repo_path)
                if resp.status_code != 200:
                    print(f"  skipped {repo_path} (HTTP {resp.status_code})")
                    continue
                url = page_url(cfg["site_base"], repo_path)
                (target / local_name(repo_path)).write_text(f"{SOURCE_PREFIX}{url} -->\n{resp.text}")
                count += 1
                print(f"  {folder}: {repo_path}")
    return count
