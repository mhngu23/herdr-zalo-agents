"""Secrets never reach Zalo. Most cases are those of herdr-telegram-agents (MIT, see licenses/)."""

import time

import pytest

from conftest import TOKEN

ANTHROPIC = "sk-" + "ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEfGhIjKlMnOpQr"
CLASSIC = "ghp_" + "aB3dE5fG7hJ9kL1mN2pQ4rS6tU8vW0xY2zA4"
FINE = "github_pat_" + "11ABCDEFG0_aB3dE5fG7hJ9kL1mN2pQ4rS6tU8vW0xY2zA4cD6eF8gH0"
OTHER_BOT = "9876543210:" + "BBGf3kJd9sLq2mN8pR4tV6wX0yZ1bC3dE5g"


async def shown(two, text):
    two.reply("t1", text)
    [answer] = await two.says("last 1")
    start = "Last reply of 1, Paper:\n"
    assert answer.startswith(start)
    return answer.removeprefix(start)


@pytest.mark.parametrize("text, expected", [
    ("key sk-" + "proj-abcdefghijklmnopqrstuvwxyz0123 ok", "key sk-…0123 ok"),
    ("ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij", "ghp_…ghij"),
    ("github_pat_" + "11ABCDEFG0abcdefghijklmnopqrstuvwxyz", "github_pat_…wxyz"),
    ("AKIA" + "IOSFODNN7EXAMPLE", "AKIA…MPLE"),
    ("xoxb-" + "123456789012-abcdefghijklmnop", "xoxb-…mnop"),
    ("glpat-" + "abcdefghijklmnopqrstuv", "glpat-…stuv"),
    ("AIza" + "SyA1234567890abcdefghijklmnopqrstuv", "AIza…stuv"),
    ("eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcdefghijklmnop", "eyJ…mnop"),
    ("Authorization: Bearer abcdefghijklmnopqrstuvwxyz", "Authorization: Bearer …wxyz"),
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "Authorization: Basic …ZA=="),
    ("sk_live_" + "abcdefghijklmnopqrstuvwx", "sk_live_…uvwx"),
    ("HF=hf_" + "AbCdEfGhIjKlMnOpQrStUvWxYz01234567", "HF=hf_…4567"),
    ("npm_" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", "npm_…6789"),
    ("https://hooks.slack.com/services/" + "T0123ABCD/B0456EFGH/abcdefghijklmnopqrstuvwx",
     "https://hooks.slack.com/services/…uvwx"),
    ("password=hunter2secret", "password=[redacted]"),
    ('API_KEY: "abcdefghijkl"', 'API_KEY: "[redacted]"'),
    ("DB_PASSWORD=supersecret1", "DB_PASSWORD=[redacted]"),
    ("DB_PASS=supersecret1", "DB_PASS=[redacted]"),
    ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI" + "K7MDENGbPxRfiCYEXAMPLEKEY", "AWS_SECRET_ACCESS_KEY=[redacted]"),
    ("https://x.example/cb?access_token=abcdefgh12345678&state=1",
     "https://x.example/cb?access_token=[redacted]&state=1"),
    ('{"password": "hunter2secret"}', '{"password": "[redacted]"}'),
    ('password = "correct horse battery"', 'password = "[redacted]"'),
    ("**API_KEY**: hunter2hunter2hunter2", "**API_KEY**: [redacted]"),
    ("**password**: `hunter2hunter2`", "**password**: `[redacted]`"),
    ("| `DB_PASSWORD` | `hunter2hunter2` |", "| `DB_PASSWORD` | `[redacted]` |"),
    ("postgres://app:pa55word@db.local/app", "postgres://app:[redacted]@db.local/app"),
    ("redis://:s3cr@tpassw0rd@cache.local:6379/0", "redis://:[redacted]@cache.local:6379/0"),
    ("mysql -u root -pS3cretPass app < dump.sql", "mysql -u root -p[redacted] app < dump.sql"),
    ("sshpass -p 'hunter2!' ssh deploy@host", "sshpass -p '[redacted]' ssh deploy@host"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----\nrest", "[redacted]\nrest"),
    ("text\n-----BEGIN PRIVATE KEY-----\nMIIEow\nMIIB", "text\n[redacted]"),
    # a key without its end: the lines that look like one
    ("-----BEGIN RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,0A1B\n\nMIIEow+/\nab3=\nand then",
     "[redacted]\nand then"),
    ("-----BEGIN PRIVATE KEY-----\n" + "aB3d" * 12 + "' > key.pem; del x", "[redacted]' > key.pem; del x"),
    ('"-----BEGIN PRIVATE KEY-----\\nMIIEow+/abc\\nMIIB', '"[redacted]'),
    ("  1 -----BEGIN PRIVATE KEY-----\n  2 MIIEow+/abc\n  3 MIIB\n  4 the end", "1 [redacted]\n  4 the end"),
    ("curl https://api.telegram.org/bot" + OTHER_BOT + "/getMe", "curl https://api.telegram.org/bot[redacted]/getMe"),
    (f"curl https://bot-api.zaloplatforms.com/bot{TOKEN}/getMe",
     "curl https://bot-api.zaloplatforms.com/bot[redacted]/getMe"),
    # given to a flag or in a header
    ("tool --password hunter2 x", "tool --password [redacted] x"), ("tool --token=abc x", "tool --token=[redacted] x"),
    ("tool --api-key  a1b2 x", "tool --api-key  [redacted] x"),
    ("az --client-secret 'a b' x", "az --client-secret '[redacted]' x"),
    ('tool --db-password "a b" x', 'tool --db-password "[redacted]" x'),
    ('tool --password "a\\"b" x', 'tool --password "[redacted]" x'),
    ("tool --password '$ecret1' x", "tool --password '[redacted]' x"),
    ("tool --password '-abc' x", "tool --password '[redacted]' x"),
    ("New-X -Password abc -Name y", "New-X -Password [redacted] -Name y"),
    ("New-X -ApiKey:abc1 y", "New-X -ApiKey:[redacted] y"),
    ("curl --pass abc x", "curl --pass [redacted] x"),
    ("openssl rsa -passin pass:abc -in x", "openssl rsa -passin [redacted] -in x"),
    ("tool --password \\\n  hunter2 x", "tool --password \\\n  [redacted] x"),
    ("ConvertTo-SecureString 'abc' -AsPlainText", "ConvertTo-SecureString '[redacted]' -AsPlainText"),
    ("aws configure set aws_secret_access_key abc", "aws configure set aws_secret_access_key [redacted]"),
    ("setx API_TOKEN abc", "setx API_TOKEN [redacted]"),
    ("docker login -u me -p hunter2 ghcr.io", "docker login -u me -p [redacted] ghcr.io"),
    ("docker login ghcr.io -phunter2", "docker login ghcr.io -p[redacted]"),
    ("podman login \\\n -u me \\\n -p hunter2", "podman login \\\n -u me \\\n -p [redacted]"),
    ("redis-cli -h x -a hunter2 ping", "redis-cli -h x -a [redacted] ping"),
    ("curl -u me:abc https://x", "curl -u me:[redacted] https://x"),
    ("curl -sSu me:abc https://x", "curl -sSu me:[redacted] https://x"),
    ("curl -ume:abc https://x", "curl -ume:[redacted] https://x"),
    ('curl "https://x?a=1&b=2" -u "me:a b"', 'curl "https://x?a=1&b=2" -u "me:[redacted]"'),
    ("curl https://x \\\n  --user 'me:abc'", "curl https://x \\\n  --user 'me:[redacted]'"),
    ("curl.exe --proxy-user me:abc x", "curl.exe --proxy-user me:[redacted] x"),
    ("curl -H 'Authorization: token a1b2c3' x", "curl -H 'Authorization: token [redacted]' x"),
    ('{"Authorization": "ApiKey a1b2c3"}', '{"Authorization": "ApiKey [redacted]"}'),
    ("tool --password a\\ b x", "tool --password [redacted] x"),
    ('tool --password a"b c" x', "tool --password [redacted] x"),
    ("""curl -u me:"a b" x""", """curl -u me:"[redacted]" x"""),
    ("""curl -u "me":ab x""", """curl -u "me":[redacted] x"""),
    ("""sh -c "tool --password \\"a b\\" x" """, """sh -c "tool --password \\"[redacted]\\" x\""""),
    ('sh -c "tool --password ab" && del x "y"', 'sh -c "tool --password [redacted]" && del x "y"'),
    ("Authorization: a1b2c3", "Authorization: [redacted]"),
    ("authorization: Bearer a1b2", "authorization: Bearer [redacted]"),
    # wrapped by a terminal
    (f"key {ANTHROPIC[:40]}\n  {ANTHROPIC[40:]} ok", "key sk-…OpQr ok"),
    (f"export GH={CLASSIC[:20]}\n{CLASSIC[20:]}", "export GH=ghp_…2zA4"),
    (f"{FINE[:30]}\r\n{FINE[30:]}", "github_pat_…8gH0"),
    (f"id {OTHER_BOT[:25]}\n   {OTHER_BOT[25:]}\nnext line", "id [redacted]\nnext line"),
    (f"id {TOKEN[:12]}\n  {TOKEN[12:30]}\n{TOKEN[30:]} ok", "id [redacted] ok"),
    # but the next line stays when it isn't part of the token
    (f"{ANTHROPIC}\nexport FOO=1", "sk-…OpQr\nexport FOO=1"),
    (f"  1. Yes {ANTHROPIC}\n  2. No", "1. Yes sk-…OpQr\n  2. No"),
    # and invisible characters don't help a secret through
    ("sk-abcdefghij\u200bklmnopqrs\x1btuvwx", "sk-…uvwx"),
    *[(f"sk-abcdefghij{char}klmnopqrstuvwx", "sk-…uvwx")
      for char in "\u034f\u3164\u2800\ufe0f\u00ad\u061c\u200d\u200e\u202e\u2064\u2066\U000e0041"],
])
async def test_a_secret_is_masked(two, text, expected):
    assert await shown(two, text) == expected


@pytest.mark.parametrize("text", [
    "token: none", "password reset email sent", "sk- alone and sk-short", "12345:abc", "Bearer of bad news",
    "the ghost_of a key", "AKIA is a prefix", '"tokens": 12', "TOKEN_LIMIT=4000", "git@github.com:org/repo.git",
    "https://example.com:8443/path", "| Token | Description |", "| api_key | string | yes |", "mysql -u root -p app",
    "mkdir -p dir", "python -u x.py", "docker run -u 1000:1000 -p 8080:80 x", "docker login --password-stdin ghcr.io",
    "docker login ghcr.io; mkdir -p dir", "ssh -p 22 host", "cd login; mkdir -p dir", "curl x | python -u C:\\x.py",
    "curl -u me https://x", "curl -o out https://x:8080/y", "tool --max-tokens 4096 --token-type jwt",
    "tool --token --x",
    "tool --token $TOKEN", 'tool --password "$PW" x', "tool -Token $env:TOKEN", "tool --token $(gcloud auth token)",
    "tool --token <token>", "tool -Token (Get-Content t)", "psql --no-password db", "gh auth login --with-token < x",
    "`--token` is needed",
    'curl -u "me:$PW" x', 'curl -H "Authorization: Bearer $TOKEN" x', "curl -H 'Authorization: token {token}'",
    "Authorization: required for all", "git add -u src:x", "Great \u2764\ufe0f",
    "redis://cache.local:6379/0", "2026-10-01 12:34:56\n" + "a" * 40, "Mật khẩu đã đổi, xem README",
])
async def test_ordinary_text_is_left_alone(two, text):
    assert await shown(two, text) == text


async def test_a_secret_is_masked_before_the_text_is_split(two):
    secret = "sk-" + "abcdefghijklmnopqrstuvwxyz" * 3
    for before in range(1850, 2050, 20):
        two.reply("t1", "x" * before + " " + secret + " " + "y" * 1000)
        answers = await two.says("last 1")
        assert len(answers) == 2
        assert "abcdefgh" not in "".join(answers)


async def test_a_secret_is_masked_in_a_file_and_in_its_ending(two):
    two.reply("t2", "word " * 2000 + "password=hunter2secret and " + "sk-" + "abcdefghijklmnopqrstuvwx")

    await two.says("last 2")
    [(_, _, data, _)] = two.zalo.files
    [answer] = await two.finish("t2")

    for text in (data.decode(), answer):
        assert "hunter2" not in text and "abcdefgh" not in text and "password=[redacted]" in text


async def test_a_secret_in_a_name_is_masked_also_when_the_name_is_cut(two):
    two.agent("t1", "deploy sk-" + "abcdefghijklmnopqrstuvwxyz0123456789")
    two.agent("t2", "x" * 30 + f" {TOKEN}", "blocked")

    for text in ("list", "1", "1: hi", "2: hi", "esc 1", "mute 1", "last 1"):
        for answer in await two.says(text):
            assert "abcdef" not in answer and TOKEN[:6] not in answer


@pytest.mark.parametrize("piece", ["token-", "a-b.", "eyJ-", "x://", "-----BEGIN PRIVATE",
                                   "-----BEGIN PRIVATE KEY-----\n", "-----BEGIN PRIVATE KEY-----A ",
                                   "mysql ", "secret\n", "docker login ", "curl -u ", "curl a:", "--password ", "-token",
                                   "--", "Authorization: ", "Authorization", "\\\"", '--token "\\',
                                   "redis-cli ", "setx token ",
                                   "1234567890\n", "| token ", "a" * 50, " \t"])
async def test_masking_a_long_text_does_not_hang(two, piece):
    two.reply("t1", "x" + piece * (200_000 // len(piece)))
    start = time.monotonic()

    await two.says("last 1")

    assert time.monotonic() - start < 5
