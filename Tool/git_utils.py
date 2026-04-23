"""
Thin GitHub/GitUtils for tests-generator only (recommend_pr_owner and PR-creation helpers).

Requires a GitHub personal access token: set env GITHUB_TOKEN, or pass token= to GitUtils.
"""

import base64
import hashlib
import logging
import os
from functools import cached_property
from typing import Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)


class GitUtils:
    BASE_GITHUB_URL = f"https://api.github.com/repos/<your-organization>"

    def __init__(self, token: Optional[str] = None, verbose: bool = False):
        self._token = token
        self.verbose = verbose

    def _resolve_token(self) -> str:
        if self._token is not None:
            return self._token
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise ValueError("GitHub API token missing: set GITHUB_TOKEN or pass token= to GitUtils.")
        return token

    @cached_property
    def request_headers(self):
        logger.info("Building GitHub API request headers (GITHUB_TOKEN or token=).")
        token = self._resolve_token()
        return {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}

    def _list_recent_commits(self, branch: Optional[str], repo: str, limit: int) -> List[dict]:
        """
        List recent commits on a branch via GitHub API.
        Paginates through the API (max 100 per page) until limit commits are collected.

        Args:
            branch: Branch to list commits from. If None, GitHub uses repo default branch.
            repo: Repository name.
            limit: Max number of commits to return (will iterate API pages if needed).

        Returns:
            List of commit items with sha and commit.author (name, email).
        """
        if self.verbose:
            print(f"_list_recent_commits inputs: branch={branch!r}, repo={repo!r}, limit={limit!r}")
        url = f"{self.BASE_GITHUB_URL}/{repo}/commits"
        per_page = min(limit, 100)  # GitHub API max per_page is 100
        result = []
        page = 1
        while len(result) < limit:
            params = {"per_page": per_page, "page": page}
            if branch is not None:
                params["sha"] = branch
            response = requests.get(url, headers=self.request_headers, params=params)
            response.raise_for_status()
            data = response.json()
            if not data:
                break
            result.extend(data)
            if len(data) < per_page:
                break
            if len(result) >= limit:
                result = result[:limit]
                break
            page += 1
        if self.verbose:
            print(f"_list_recent_commits output: len={len(result)}")
        return result

    def _commit_diff_contains(self, sha: str, search_string: str, repo: str) -> bool:
        """
        Check whether a commit's diff contains the given string (GitHub API only).

        Args:
            sha: Commit SHA.
            search_string: String to search for in the diff.
            repo: Repository name.

        Returns:
            True if the diff contains the string, False otherwise (including on error or missing patch).
        """
        if self.verbose:
            print(f"_commit_diff_contains inputs: sha={sha!r}, search_string={search_string!r}, repo={repo!r}")
        url = f"{self.BASE_GITHUB_URL}/{repo}/commits/{sha}"
        headers = {**self.request_headers, "Accept": "application/vnd.github.diff"}
        response = requests.get(url, headers=headers)
        if not response.ok:
            out = False
        else:
            out = search_string in response.text
        if self.verbose:
            print(f"_commit_diff_contains output: {out}")
        return out

    def get_commits_with_change_containing(
        self,
        search_string: str,
        branch: Optional[str] = None,
        repo: str = "bi",
        limit: int = 50,
    ) -> List[dict]:
        """
        Find recent commits whose diff contains the given string (GitHub API only).
        Only commits in the requested branch and limit window are considered.

        Args:
            search_string: String to search for in each commit's diff.
            branch: Branch to scan. If None, uses repo default branch.
            repo: Repository name.
            limit: Max number of recent commits to fetch and check.

        Returns:
            List of commit records with keys: sha, author_email, author_name.
        """
        if self.verbose:
            print(
                f"get_commits_with_change_containing inputs: search_string={search_string!r}, "
                f"branch={branch!r}, repo={repo!r}, limit={limit}"
            )
        commits = self._list_recent_commits(branch=branch, repo=repo, limit=limit)
        result = []
        for c in commits:
            if not self._commit_diff_contains(c["sha"], search_string, repo):
                continue
            author = (c.get("commit") or {}).get("author") or {}
            result.append(
                {
                    "sha": c["sha"],
                    "author_email": author.get("email") or "",
                    "author_name": author.get("name") or "",
                }
            )
        if self.verbose:
            print(f"get_commits_with_change_containing output: len={len(result)}, commits={result}")
        return result

    @staticmethod
    def get_author_commit_counts(commits: List[dict], verbose: bool = False) -> Dict[Tuple[str, str], int]:
        """
        Aggregate commit counts by author (email, name).

        Args:
            commits: List of commit records with author_email, author_name.
            verbose: If True, print inputs and output.

        Returns:
            Mapping (author_email, author_name) -> number of commits.
        """
        if verbose:
            print(f"get_author_commit_counts inputs: len(commits)={len(commits)}")
        counts = {}
        for c in commits:
            key = (c.get("author_email") or "", c.get("author_name") or "")
            counts[key] = counts.get(key, 0) + 1
        if verbose:
            print(f"get_author_commit_counts output: {counts}")
        return counts

    @staticmethod
    def choose_recommended_owner(
        commits: List[dict], author_counts: Dict[Tuple[str, str], int], verbose: bool = False
    ) -> Optional[dict]:
        """
        Choose a single recommended owner: author with most commits; if tie, most recent.

        Args:
            commits: List of commit records (order = most recent first).
            author_counts: Mapping (email, name) -> count from get_author_commit_counts.
            verbose: If True, print inputs and output.

        Returns:
            Dict with email and name, or None if no commits.
        """
        if verbose:
            print(f"choose_recommended_owner inputs: len(commits)={len(commits)}, author_counts={author_counts}")
        if not commits or not author_counts:
            out = None
        else:
            max_count = max(author_counts.values())
            authors_with_max = [k for k, v in author_counts.items() if v == max_count]
            out = None
            for c in commits:
                key = (c.get("author_email") or "", c.get("author_name") or "")
                if key in authors_with_max:
                    out = {"email": key[0], "name": key[1]}
                    break
        if verbose:
            print(f"choose_recommended_owner output: {out}")
        return out

    def recommend_pr_owner(
        self,
        search_string: str,
        branch: Optional[str] = None,
        repo: str = "bi",
        limit: int = 500,
    ) -> Optional[dict]:
        """
        Recommend a Git user to tag as PR owner based on recent commits whose diff contains the string.
        Uses only GitHub API. Only commits in the requested branch and limit window are considered.

        Args:
            search_string: String to search for in commit diffs (e.g. file path or symbol).
            branch: Branch to scan. If None, uses repo default branch.
            repo: Repository name.
            limit: Max number of recent commits to fetch and check (affects API call volume).

        Returns:
            Dict with keys email, name for the recommended owner, or None if no matching commits.
        """
        if self.verbose:
            print(
                f"recommend_pr_owner inputs: search_string={search_string!r}, "
                f"branch={branch!r}, repo={repo!r}, limit={limit}"
            )
        commits = self.get_commits_with_change_containing(
            search_string=search_string, branch=branch, repo=repo, limit=limit
        )
        author_counts = self.get_author_commit_counts(commits, verbose=self.verbose)
        out = self.choose_recommended_owner(commits, author_counts, verbose=self.verbose)
        if self.verbose:
            print(f"recommend_pr_owner output: {out}")
        return out

    def get_file_content_from_github(self, file_path: str, repo: str = "bi", branch: str = "master") -> Tuple[str, str]:
        """
        Get the content of a file from GitHub, together with its sha.

        Args:
            file_path: The path to the file in the repo.
            repo: The repo to get the file from. Defaults to "bi".
            branch: The branch to get the file from. Defaults to "master".

        Returns:
            Tuple[str, str]: The content of the file and its sha.
        """
        url = f"{self.BASE_GITHUB_URL}/{repo}/contents/{file_path}"
        params = {"ref": branch}
        response = requests.get(url, headers=self.request_headers, params=params)
        if response.ok:
            file_content = response.json()
            content = base64.b64decode(file_content["content"]).decode("utf-8")
            return content, file_content["sha"]
        else:
            response.raise_for_status()

    def get_latest_commit_sha_for_branch(self, branch: str = "master", repo: str = "bi") -> str:
        """
        Get the latest commit SHA for the branch.

        Args:
            branch: The branch to get the latest commit SHA for. Defaults to "master".
            repo: The repo to get the latest commit SHA from. Defaults to "bi".

        Returns:
            The latest commit SHA.
        """
        url = f"{self.BASE_GITHUB_URL}/{repo}/git/refs/heads/{branch}"
        print(f"Getting latest commit SHA for branch: {branch}")
        response = requests.get(url, headers=self.request_headers)
        response.raise_for_status()
        return response.json()["object"]["sha"]

    def create_new_branch(self, branch_name: str, latest_sha: str, repo: str = "bi") -> dict:
        """
        Create a new branch if it doesn't already exist and return the branch details.

        Args:
            branch_name: The name of the branch to create.
            latest_sha: The latest commit SHA to create the branch from.
            repo: The repo to create the branch in. Defaults to "bi".

        Returns:
            The branch details.
        """
        url = f"{self.BASE_GITHUB_URL}/{repo}/git/refs"
        ref = f"refs/heads/{branch_name}"
        data = {"ref": ref, "sha": latest_sha}
        print(f"Creating new branch: {branch_name}")
        response = requests.post(url, headers=self.request_headers, json=data)
        if response.ok:
            return response.json()

        if response.status_code == 422:
            print(f"Branch {branch_name} already exists, getting existing branch sha")
            existing_url = f"{self.BASE_GITHUB_URL}/{repo}/git/refs/heads/{branch_name}"
            response = requests.get(existing_url, headers=self.request_headers)
            if response.ok:
                return response.json()
        else:
            raise Exception(f"Failed to create branch: {response.status_code}, {response.text}")

    def update_file_in_branch(
        self,
        branch: str,
        new_content: str,
        file_path: str,
        committer: dict = None,
        commit_message: str = "BI Git Automation (Update)",
        base_branch: str = "master",
        repo: str = "bi",
    ) -> dict:
        """
        Update the file content in the specified branch with the new content.

        Args:
            branch: The branch to update the file in.
            file_path: The path to the file to update.
            new_content: The new content to update the file with. Will be base64 encoded.
            committer: The committer details. Should be a dict with "name" and "email" keys.
            commit_message: The commit message.
            base_branch: The branch to diverge off from. Defaults to "master".
            repo: The repo to update the file in. Defaults to "bi".

        Returns:
            The response dict from the GitHub API.
        """
        url = f"{self.BASE_GITHUB_URL}/{repo}/contents/{file_path}"
        try:
            current_content, sha = self.get_file_content_from_github(file_path=file_path, repo=repo, branch=branch)
        except requests.exceptions.HTTPError:
            print(f"Branch {branch} doesn't have file yet, getting SHA from base branch: {base_branch}")
            current_content, sha = self.get_file_content_from_github(file_path=file_path, repo=repo, branch=base_branch)

        current_content_hash = hashlib.sha256(current_content.encode()).hexdigest()
        new_content_hash = hashlib.sha256(new_content.encode()).hexdigest()

        if current_content_hash == new_content_hash:
            print(f"File content in branch '{branch}' is already up-to-date. Skipping update.")
            return {"status": "unchanged"}

        data = {
            "message": commit_message,
            "content": base64.b64encode(new_content.encode()).decode(),
            "sha": sha,
            "branch": branch,
        }
        if committer:
            data["committer"] = committer

        print(f"Updating file content for branch: {branch}, file: {file_path}")
        response = requests.put(url, headers=self.request_headers, json=data)
        if not response.ok:
            raise Exception(f"Failed to update file: {response.status_code}, {response.text}")
        return response.json()

    def create_pull_request(self, title: str, head: str, base: str, body: str, repo: str = "bi") -> dict:
        """
        Create a new pull request.

        Args:
            title: The title of the pull request.
            head: The branch to create the pull request from.
            base: The branch to create the pull request to.
            body: The body of the pull request.
            repo: The repo to create the pull request in. Defaults to "bi".

        Returns:
            The pull request details.
        """
        url = f"{self.BASE_GITHUB_URL}/{repo}/pulls"
        data = {"title": title, "head": head, "base": base, "body": body}
        print(f"Creating new pull request titled: {title}")
        response = requests.post(url, headers=self.request_headers, json=data)
        if response.status_code == 201:
            print(f"PR created successfully: {response.json()['html_url']}")
            return response.json()
        else:
            raise Exception(f"Failed to create PR: {response.status_code}, {response.text}")

    def is_pr_already_open_for_branch(self, branch: str, repo: str = "bi") -> bool:
        """
        Check if there's an open pull request for the given branch.

        Args:
            branch: The branch name to check for open PRs.
            repo: The repository to check in. Defaults to "bi".

        Returns:
            True if there's an open PR for the branch, False otherwise.
        """
        pr_url = f"{self.BASE_GITHUB_URL}/{repo}/pulls"
        response = requests.get(pr_url, headers=self.request_headers, params={"head": branch, "state": "open"})
        if not response.ok:
            raise Exception(f"Failed to check for open PRs: {response.status_code}, {response.text}")
        return len(response.json()) > 0
