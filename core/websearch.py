import re
import html as htmllib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Sexta-Feira/1.0'}

_POOL = ThreadPoolExecutor(max_workers=2)
_CACHE = {}
_CACHE_TTL_S = 300
_CACHE_LOCK = threading.Lock()


def wikipedia_summary(query, timeout=2.0):
    try:
        # Uma única requisição já traz o resumo da primeira página encontrada.
        r = httpx.get(
            'https://pt.wikipedia.org/w/api.php',
            params={
                'action': 'query',
                'generator': 'search',
                'gsrsearch': query,
                'gsrlimit': 1,
                'prop': 'extracts',
                'exintro': 1,
                'explaintext': 1,
                'format': 'json',
            },
            timeout=timeout, headers=UA,
        )
        pages = r.json().get('query', {}).get('pages', {})
        for page in pages.values():
            extract = page.get('extract', '')
            if extract:
                return extract
        return ''
    except Exception:
        return ''


def ddg_search(query, limit=4, timeout=2.0):
    try:
        r = httpx.get('https://lite.duckduckgo.com/lite/', params={'q': query}, timeout=timeout, headers=UA)
        text = r.text
        results = []
        for m in re.finditer(r'<a[^>]*class="result-link"[^>]*>(.*?)</a>', text, re.S):
            title = htmllib.unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip()
            if title:
                results.append(title)
            if len(results) >= limit:
                break
        return results
    except Exception:
        return []


# Só aciona busca na web para informações atuais/que mudam com o tempo;
# perguntas gerais o modelo local responde sem o custo de latência da rede.
KNOWLEDGE_RE = re.compile(
    r'\b(?:noticias?|preco|cotacao|quanto custa|quanto ta|quem ganhou|quem venceu|'
    r'resultado (?:do|da|de)|placar|aconteceu hoje|novidades?|lancamento|'
    r'versao atual|ultima versao|atual|ultimo|ultima)\b'
)


def looks_like_knowledge_question(q):
    return bool(KNOWLEDGE_RE.search(q))


def search_context(query, chars=500, timeout=2.0):
    key = query.strip().lower()
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
    if cached and now - cached[0] < _CACHE_TTL_S:
        return cached[1]

    # Wikipedia e DuckDuckGo em paralelo, com orçamento total de ~timeout.
    wiki_future = _POOL.submit(wikipedia_summary, query, timeout)
    ddg_future = _POOL.submit(ddg_search, query, 4, timeout)
    result = ''
    try:
        wiki = wiki_future.result(timeout=timeout + 0.2)
    except Exception:
        wiki = ''
    if wiki:
        result = wiki[:chars]
    else:
        try:
            results = ddg_future.result(timeout=0.2)
        except Exception:
            results = []
        if results:
            result = 'Resultados da busca: ' + ' | '.join(results)

    with _CACHE_LOCK:
        _CACHE[key] = (now, result)
    return result
