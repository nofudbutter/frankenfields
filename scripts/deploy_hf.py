"""Upload the repository to a Hugging Face Docker Space.

Usage: HF_TOKEN=hf_xxx python scripts/deploy_hf.py <user>/frankenfields
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]
repo_id = sys.argv[1]
api = HfApi(token=os.environ["HF_TOKEN"])
api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
ignore = [".venv/*", "cache/*", "runs/*", ".git/*", "**/__pycache__/*", ".pytest_cache/*", ".hypothesis/*", "local_data.toml"]
with tempfile.TemporaryDirectory() as tmp:
    card = Path(tmp) / "README.md"
    shutil.copy(ROOT / "deploy/huggingface/README.md", card)
    api.upload_folder(folder_path=str(ROOT), repo_id=repo_id, repo_type="space", ignore_patterns=ignore + ["README.md"])
    api.upload_file(path_or_fileobj=str(card), path_in_repo="README.md", repo_id=repo_id, repo_type="space")
print(f"https://huggingface.co/spaces/{repo_id}")
