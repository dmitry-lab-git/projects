"""
Service for automatic Git updates pushed to an isolated orphan branch (auto_updates).
"""
import fcntl
import logging
import os
import subprocess
import tempfile
import time

logger = logging.getLogger(__name__)

REPO_DIR = "/home/fujitsu-u745/Projects"
LOCK_FILE = "/tmp/dmitry_lab_git_push.lock"
AUTO_UPDATES_BRANCH = "auto_updates"


def _git(
    args: list[str],
    env: dict[str, str],
    timeout: int = 60,
    check: bool = True,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=check,
        timeout=timeout,
    )


def run_git_push(files_to_add: list, commit_message: str) -> bool:
    tmp_index = None
    try:
        with open(LOCK_FILE, "w") as lock_fp:
            fcntl.flock(lock_fp, fcntl.LOCK_EX)

            existing = [
                f.replace("\\", "/").lstrip("/")
                for f in files_to_add
                if os.path.exists(os.path.join(REPO_DIR, f))
            ]
            if not existing:
                logger.error(f"CRON Git: файлов не найдено в {REPO_DIR}: {files_to_add}")
                return False

            fd, tmp_index = tempfile.mkstemp(prefix="auto_updates_idx_")
            os.close(fd)
            os.unlink(tmp_index)

            env = os.environ.copy()
            env["GIT_INDEX_FILE"] = tmp_index
            base_env = os.environ.copy()

            ref = f"refs/heads/{AUTO_UPDATES_BRANCH}"
            if _git(["rev-parse", "--verify", "--quiet", ref], base_env, check=False).returncode == 0:
                _git(["read-tree", ref], env)

            for rel_path in existing:
                full_path = os.path.join(REPO_DIR, rel_path)
                blob_sha = _git(["hash-object", "-w", full_path], env).stdout.strip()
                _git(["update-index", "--add", "--cacheinfo", f"100644,{blob_sha},{rel_path}"], env)

            tree_sha = _git(["write-tree"], env).stdout.strip()
            commit_sha = _git(["commit-tree", tree_sha, "-m", commit_message], env).stdout.strip()

            _git(["update-ref", ref, commit_sha], base_env)

            refspec = f"{commit_sha}:{ref}"
            for attempt in range(3):
                try:
                    _git(["push", "--force", "origin", refspec], base_env, timeout=60)
                    logger.info(f"CRON Git: {existing} -> origin/{AUTO_UPDATES_BRANCH} OK")
                    time.sleep(5)
                    return True
                except subprocess.CalledProcessError as e:
                    logger.warning(
                        f"CRON Git push неудачен (попытка {attempt + 1}): {e.stderr or e}"
                    )
                    time.sleep(5 * (attempt + 1))

            return False
    except Exception as e:
        logger.error(f"CRON Git Ошибка: {e}")
        return False
    finally:
        if tmp_index and os.path.exists(tmp_index):
            os.unlink(tmp_index)
