"""Announces a release on Discord (in Turkish), see .github/workflows/discord.yml

Needs the variables REPO, TAG and DISCORD_WEBHOOK; without the last one it only
prints the message."""
import json
import os
import re
import urllib.request

LIMIT = 3500           # Discord allows 4096 characters


def turkish(body):
    """The Turkish part of the release notes, or everything if there is none"""
    body = body.replace("\r\n", "\n")
    part = re.search(r"^## Türkçe[ \t]*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    text = part.group(1) if part else body
    text = re.sub(r"^\*\*Güncelleme:\*\* `lastminute --update`[ \t]*$", "", text, flags=re.M)   # has its own field
    text = re.sub(r"^-{3,}[ \t]*$", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > LIMIT:
        text = text[:LIMIT].rsplit("\n", 1)[0] + "\n…"
    return text


def message(release, repo):
    home, tag = f"https://github.com/{repo}", release["tag_name"]
    return {
        "username": "LastMinute",
        "avatar_url": f"https://raw.githubusercontent.com/{repo}/{tag}/lastminute/ui/lastminute.png",
        "allowed_mentions": {"parse": []},
        "embeds": [{
            "title": f"🎉 LastMinute {tag.lstrip('v')} yayında!",
            "url": release["html_url"],
            "description": "### Neler değişti?\n" + (turkish(release.get("body") or "") or "Ayrıntılar sürüm sayfasında."),
            "color": 0xE02424,
            "thumbnail": {"url": f"https://raw.githubusercontent.com/{repo}/{tag}/lastminute/ui/lastminute.png"},
            "fields": [
                {"name": "🔄 Güncelleme", "value": "```\nlastminute --update\n```"},
                {"name": "🔗 Bağlantılar", "value": f"[Sürüm sayfası]({release['html_url']}) • "
                                                    f"[Kurulum]({home}/blob/main/README.tr.md#kurulum) • "
                                                    f"[Hata bildir]({home}/issues)"},
            ],
            "footer": {"text": "Linux için anlık tekrar kaydedici"},
            "timestamp": release["published_at"],
        }],
    }


def call(url, data=None, **headers):
    request = urllib.request.Request(url, data, {"User-Agent": "LastMinute-release", **headers})
    with urllib.request.urlopen(request, timeout=20) as r:
        return r.read()


def main():
    repo = os.environ["REPO"]
    token = os.environ.get("GITHUB_TOKEN")
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    release = json.loads(call(f"https://api.github.com/repos/{repo}/releases/tags/{os.environ['TAG']}", **auth))
    text = message(release, repo)
    hook = os.environ.get("DISCORD_WEBHOOK")
    if not hook:
        return print(json.dumps(text, ensure_ascii=False, indent=1))
    call(hook, json.dumps(text).encode(), **{"Content-Type": "application/json"})
    print("sent")


if __name__ == "__main__":
    main()
