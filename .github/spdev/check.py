"""Проверки общего Git Workflow v1."""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

PAIRS = {"Codex": {"Harness"}, "Harness": {"Codex"}, "Antigravity": {"Codex", "Harness"}}


def marker(body, label, values):
    matches = re.findall(rf"^{label}: ({'|'.join(values)})[ \t]*\r?$", body or "", re.M)
    return matches[0] if len(matches) == 1 else None


def accepted(pr, reviews):
    executor = marker(pr["body"], "SPDev-Executor", PAIRS)
    author = pr["user"]["login"].lower()
    head = pr["head"]["sha"]
    decisive = {}
    for review in sorted(reviews, key=lambda item: item["id"]):
        login = (review.get("user") or {}).get("login", "").lower()
        if login and review["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            decisive[login] = review
    for login, review in decisive.items():
        agent = marker(review["body"], "SPDev-Acceptor", PAIRS)
        if (login != author and agent in PAIRS.get(executor, ())
                and review["state"] == "APPROVED" and review["commit_id"] == head
                and review["user"].get("type") == "User"
                and review["author_association"] in {"OWNER", "MEMBER", "COLLABORATOR"}):
            return executor, author, agent, login, head
    raise ValueError("Требуется независимый GitHub Approve с SPDev-Acceptor на текущем SHA.")


def github_review():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    repo = os.environ["GITHUB_REPOSITORY"]
    number = int(event["pull_request"]["number"])
    api = os.environ["GITHUB_API_URL"]
    headers = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}

    def fetch(path):
        with urllib.request.urlopen(urllib.request.Request(api + path, headers=headers), timeout=30) as response:
            return json.load(response)

    path = f"/repos/{repo}/pulls/{number}"
    pr = fetch(path)
    if pr["head"]["sha"] != event["pull_request"]["head"]["sha"]:
        raise ValueError("Коммит изменился во время проверки.")
    reviews = []
    for page in range(1, 101):
        batch = fetch(f"{path}/reviews?per_page=100&page={page}")
        reviews.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError("Превышен предел страниц GitHub review.")
    executor, author, agent, reviewer, sha = accepted(pr, reviews)
    print(f"Принято: {executor} (@{author}) → {agent} (@{reviewer}), SHA {sha}")


def release(root):
    policy = json.loads((root / ".github/spdev/release.json").read_text())
    if not policy["groups"] and not policy.get("reason"):
        raise ValueError("Укажите основание для отсутствия производных версий.")
    for name, group in policy["groups"].items():
        values = []
        for field in group:
            path = field["file"]
            content = (root / path).read_text()
            if "json" in field:
                value = json.loads(content)
                for key in field["json"]:
                    value = value[key]
                if not isinstance(value, (str, int)) or isinstance(value, bool):
                    raise ValueError(f"{name}: недопустимое значение в {path}")
            else:
                matches = re.findall(field["pattern"], content, re.M)
                if len(matches) != 1 or not isinstance(matches[0], str):
                    raise ValueError(f"{name}: нужен один маркер в {path}")
                value = matches[0]
            values.append(str(value))
        if not values or any(re.fullmatch(policy["formats"][name], value) is None for value in values):
            raise ValueError(f"{name}: недопустимый формат версии.")
        if len(set(values)) != 1:
            raise ValueError(f"{name}: рассинхронизация в " + ", ".join(field["file"] for field in group))
        print(f"{name}: согласовано ({len(values)} полей).")
    if not policy["groups"]:
        print("Проверка версии: " + policy["reason"])


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["review"]:
            github_review()
        elif sys.argv[1:] == ["release"]:
            release(Path.cwd())
        else:
            raise ValueError("Использование: check.py review|release")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"SPDev: {error}", file=sys.stderr)
        sys.exit(1)
