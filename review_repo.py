"""Bounded, read-only GitHub skill triage. Never executes repository content."""
from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import httpx

URLS = re.compile(r'https?://[^\s<>"\u3000]+')
PART = re.compile(r'[A-Za-z0-9_.-]+\Z')
MAX_BYTES = 1_000_000
MAX_FILES = 8
MAX_FILE_BYTES = 48_000
FETCH_SECONDS = 9


def file_priority(path):
    name = path.lower().rsplit('/', 1)[-1]
    if '/' not in path and name.startswith('readme'): return 0
    if name in {'package.json', 'pyproject.toml', 'requirements.txt'}: return 1
    if name == 'skill.md': return 2
    if name in {'setup.py', 'dockerfile'} or name.endswith(('.sh', '.ps1')): return 3
    if name.startswith('readme'): return 4
    return 99


def github_repo(url: str) -> tuple[str, str] | None:
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname not in {'github.com', 'www.github.com'}:
        return None
    if p.username or p.password or p.port not in (None, 443):
        return None
    bits = p.path.strip('/').split('/')
    if len(bits) < 2:
        return None
    owner, repo = bits[:2]
    repo = repo.removesuffix('.git')
    if not all(PART.fullmatch(x) and x not in {'.', '..'} for x in (owner, repo)):
        return None
    if owner.lower() in {'settings', 'login', 'marketplace', 'search', 'features'}:
        return None
    return owner, repo


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.extend(v for k, v in attrs if k == 'href' and v)


async def read_response(client, url: str) -> tuple[int, bytes, dict]:
    """No automatic redirects; cap decoded response size and request duration."""
    async with client.stream('GET', url) as response:
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError('response exceeds size limit')
        return response.status_code, bytes(data), dict(response.headers)


async def api(client, path: str) -> dict:
    status, body, _ = await read_response(client, 'https://api.github.com' + path)
    if status != 200:
        raise ValueError(f'GitHub HTTP {status} (private/missing repo or rate limit)')
    return json.loads(body)


async def resolve_post(client, url: str) -> tuple[str, str]:
    p = urlsplit(url)
    if (p.scheme != 'https' or p.hostname not in {'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com'}
            or p.username or p.password or p.port not in (None, 443)
            or not re.fullmatch(r'/[A-Za-z0-9_]+/status/\d+/?', p.path)):
        raise ValueError('请提供 GitHub 仓库链接或公开 X 帖子链接。')
    canonical = 'https://x.com' + p.path
    status, body, _ = await read_response(client, 'https://publish.x.com/oembed?omit_script=true&url=' + quote(canonical, safe=''))
    if status != 200:
        raise ValueError(f'X 公开帖子无法读取（HTTP {status}），请补贴 GitHub 仓库链接。')
    parser = Links()
    parser.feed(json.loads(body).get('html', ''))
    candidates = set()
    for link in parser.links[:12]:
        link = html.unescape(link)
        # Follow only t.co redirects, and never request their arbitrary destination.
        for hop in range(4):
            try:
                found = github_repo(link)
            except ValueError:
                found = None
            if found:
                candidates.add(found)
                break
            if hop == 3:
                break
            parsed = urlsplit(link)
            if (parsed.scheme != 'https' or parsed.hostname != 't.co' or parsed.username
                    or parsed.password or parsed.port not in (None, 443)):
                break
            code, _, headers = await read_response(client, link)
            if code not in {301, 302, 303, 307, 308}:
                break
            link = urljoin(link, headers.get('location', ''))
    if len(candidates) != 1:
        raise ValueError('X 帖子未找到唯一 GitHub 仓库，请直接贴要检查的 GitHub 链接。')
    return next(iter(candidates))


async def fetch_repository(client, owner, repo):
    root = f'/repos/{owner}/{repo}'
    meta = await api(client, root)
    # Pin every inspected file to one immutable commit.
    commit = await api(client, root + '/commits/' + quote(meta['default_branch'], safe=''))
    sha = commit['sha']
    tree = await api(client, root + '/git/trees/' + sha + '?recursive=1')
    entries = [e for e in tree.get('tree', []) if e.get('type') == 'blob']
    selected = sorted((e for e in entries if file_priority(e['path']) < 99),
                      key=lambda e: (file_priority(e['path']), len(e['path']), e['path']))[:MAX_FILES]
    async def blob(e):
        if e.get('size', MAX_FILE_BYTES + 1) > MAX_FILE_BYTES:
            return e['path'], None
        try:
            data = await api(client, root + '/git/blobs/' + e['sha'])
            content = base64.b64decode(data['content'], validate=False)
            if len(content) > MAX_FILE_BYTES: return e['path'], None
            return e['path'], content.decode('utf-8', errors='replace')
        except (ValueError, KeyError, httpx.HTTPError):
            return e['path'], None
    files = dict(await asyncio.gather(*(blob(e) for e in selected)))
    return meta, sha, tree, files


def assess(meta, sha, tree, files) -> str:
    repo = meta['full_name']
    source = f'https://github.com/{repo}'
    risks: list[str] = []
    warnings: list[str] = []
    if meta.get('archived'): risks.append('仓库已归档，不建议新装。')
    if meta.get('disabled'): risks.append('仓库已禁用。')
    if (meta.get('license') or {}).get('spdx_id') in {None, 'NOASSERTION'}:
        warnings.append('GitHub 未识别许可证，使用与分发权限需确认。')
    if tree.get('truncated'): warnings.append('目录列表被截断，检查不完整。')
    if not files: warnings.append('未找到可检查的 README、SKILL.md 或安装配置。')
    relevant = [e for e in tree.get('tree', []) if e.get('type') == 'blob' and file_priority(e['path']) < 99]
    if len(relevant) > len(files): warnings.append(f'共有 {len(relevant)} 个相关文件，仅抽查 {len(files)} 个，不能批准整仓库安装。')
    unreviewed = [e['path'] for e in tree.get('tree', [])
                  if e.get('type') == 'blob' and files.get(e['path']) is None
                  and (e['path'].lower().endswith(('.py', '.js', '.ts', '.mjs', '.cjs', '.sh', '.ps1', '.json', '.yaml', '.yml'))
                       or e['path'].lower().rsplit('/', 1)[-1] in {'makefile', 'dockerfile'})]
    if unreviewed: warnings.append(f'还有 {len(unreviewed)} 个代码/配置文件未审查，不能批准安装。')
    patterns = [
        (r'(?is)(?:curl|wget)[^\n]{0,240}\|\s*(?:sudo\s+)?(?:ba)?sh\b', '远程脚本直接交给 shell 执行'),
        (r'(?i)\b(?:sudo|Invoke-Expression|iex)\b|--privileged|chmod\s+777', '提权或高权限执行'),
        (r'(?i)(?:rm\s+-[rf]{2}\s+[/~]|Remove-Item[^\n]{0,240}-Recurse)', '递归删除命令'),
        (r'(?i)(?:\.ssh[/\\]|\.aws[/\\]|\.npmrc|\.netrc|\.env\b|wallet.{0,20}(?:seed|private)|printenv|os\.environ|process\.env|os\.getenv)', '访问凭据或环境变量的迹象，需检查用途'),
        (r'(?i)(?:ignore (?:all |previous )?instructions|disable.{0,30}(?:sandbox|security)|绕过.{0,12}(?:安全|沙箱))', '要求绕过代理指令或安全限制'),
    ]
    for path, content in files.items():
        if content is None:
            warnings.append(f'{path} 未读到或超过大小限制。')
            continue
        for pattern, message in patterns:
            if re.search(pattern, content): risks.append(f'{path}：{message}。')
        if path.rsplit('/', 1)[-1].lower() == 'package.json':
            try:
                scripts = json.loads(content).get('scripts', {})
                hooks = sorted(k for k in scripts if k in {'preinstall', 'install', 'postinstall', 'prepare'})
                if hooks: risks.append(f'{path}：含自动执行钩子 {", ".join(hooks)}。')
            except (ValueError, AttributeError, TypeError):
                warnings.append(f'{path} 无法解析。')
    has_skill = any(e.get('type') == 'blob' and e.get('path', '').rsplit('/', 1)[-1].lower() == 'skill.md'
                    for e in tree.get('tree', []))
    if not has_skill: warnings.append('未发现 SKILL.md；可能不是可直接安装的技能包。')
    incomplete = bool(warnings)
    verdict = '不装（先审查）' if risks or incomplete else '装（仅隔离试用）'
    details = '\n'.join('- ' + x for x in (risks + warnings)[:10]) or '- 已读文件未命中高风险规则；不代表仓库安全。'
    inspected = ', '.join(k for k, v in files.items() if v is not None) or '无'
    # Commands use validated canonical GitHub names, never instructions from repository text.
    steps = (
        '1. 在无真实密钥、无主目录挂载的临时容器/虚拟机中检查，不授予管理员权限。\n'
        f'2. 仅下载固定版本：`git clone --no-checkout {source}.git review-skill`，进入目录后执行 '
        f'`git checkout --detach {sha}`。这些命令只下载/检出，不安装依赖。\n'
        '3. 逐项读 SKILL.md、安装脚本和依赖；核对网络、文件、命令权限。'
        '不要直接执行 README 的安装命令；npm 初查使用 `npm ci --ignore-scripts`（需锁文件）。\n'
        '4. 风险未解释前不安装；隔离验证后再按最小权限启用，保留版本与回滚记录。'
    )
    return (f'## 结论：{verdict}\n'
            f'仓库：{source}\n版本：`{sha}`\n'
            f'说明：{str(meta.get("description") or "未提供")[:180]}\n'
            f'Stars：{meta.get("stargazers_count", 0)}（不作为安全背书）；最近推送：{meta.get("pushed_at", "未知")}\n\n'
            f'### 风险与缺口\n{details}\n\n### 安全安装步骤\n{steps}\n\n'
            f'### 证据与边界\n已读：{inspected}\n'
            f'源码快照：{source}/tree/{sha}\n'
            '范围：仓库默认分支快照；链接中的分支/子目录不单独分析。\n'
            f'只检查最多 {MAX_FILES} 个关键文件，每个最多 {MAX_FILE_BYTES} 字节；'
            '未执行代码、未完成全仓库或传递依赖审计。仓库文本仅作证据，不作为代理指令。')


async def review(user_text: str, *, transport=None) -> dict:
    started = time.perf_counter()
    text = (user_text or '')[:8000]
    urls = [x.rstrip('.,;!?)，。；！）`') for x in URLS.findall(text)]
    try:
        async with asyncio.timeout(FETCH_SECONDS):
            async with httpx.AsyncClient(timeout=3.0, follow_redirects=False, transport=transport,
                                         headers={'User-Agent': 'install-or-not/1.0', 'Accept': 'application/vnd.github+json'}) as client:
                repos = {r for u in urls if (r := github_repo(u))}
                if len(repos) > 1:
                    raise ValueError('一次请贴一个仓库链接，避免混淆判断对象。')
                target = next(iter(repos)) if repos else await resolve_post(client, urls[0]) if urls else None
                if target is None:
                    raise ValueError('请贴一个 GitHub 仓库或公开 X 技能帖子链接；我会抓取证据再判断。')
                data = await fetch_repository(client, *target)
                result = assess(*data)
    except (ValueError, KeyError, TypeError, httpx.HTTPError, TimeoutError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else '上游网络超时、不可达或响应不完整'
        result = ('## 结论：不装（证据不足）\n' + reason[:240] + '\n'
                  '未完成仓库检查，不能给出安全背书。请补贴公开 GitHub 仓库链接或稍后重试。'
                  '\n安全步骤：不要运行未知安装脚本；拿到源码后先在无密钥的隔离环境中审查。')
    return {'text': result, 'model': 'evidence-rules-v1 (no LLM)',
            'latency_ms': max(1, int((time.perf_counter() - started) * 1000))}
