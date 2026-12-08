"""Read-only provider metadata. No inference, payment or secret logging."""
import json
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timezone

PROVIDERS = {
    "nvidia": {"name":"NVIDIA NIM","url":"https://integrate.api.nvidia.com/v1/models","dashboard":"https://build.nvidia.com/settings/keys"},
    "gemini": {"name":"Google Gemini","url":"https://generativelanguage.googleapis.com/v1beta/models?pageSize=100","dashboard":"https://aistudio.google.com/rate-limit"},
    "groq": {"name":"Groq","url":"https://api.groq.com/openai/v1/models","dashboard":"https://console.groq.com/settings/limits"},
    "openrouter": {"name":"OpenRouter","url":"https://openrouter.ai/api/v1/models","dashboard":"https://openrouter.ai/keys"},
    "modelscope": {"name":"ModelScope (international)","url":"https://api-inference.modelscope.ai/v1/models","dashboard":"https://modelscope.ai/my/myaccesstoken"},
    "modelscope_cn": {"name":"ModelScope (Chine)","url":"https://api-inference.modelscope.cn/v1/models","dashboard":"https://modelscope.cn/my/myaccesstoken"},
    "zai": {"name":"Z.ai","url":"https://api.z.ai/api/paas/v4/models","dashboard":"https://z.ai/manage-apikey/apikey-list"},
    "cohere": {"name":"Cohere","url":"https://api.cohere.com/v1/models?page_size=100","dashboard":"https://dashboard.cohere.com/api-keys"},
    "sambanova": {"name":"SambaNova","url":"https://api.sambanova.ai/v1/models","dashboard":"https://cloud.sambanova.ai/"},
    "cerebras": {"name":"Cerebras","url":"https://api.cerebras.ai/v1/models","dashboard":"https://cloud.cerebras.ai/"},
    "alibaba": {"name":"Alibaba Cloud (international)","url":"https://dashscope-intl.aliyuncs.com/compatible-mode/v1/models","dashboard":"https://modelstudio.console.alibabacloud.com/"},
    "siliconflow": {"name":"SiliconFlow","url":"https://api.siliconflow.com/v1/models","dashboard":"https://cloud.siliconflow.com/"},
    "cloudflare": {"name":"Cloudflare Workers AI","url":None,"dashboard":"https://dash.cloudflare.com/"},
    "devin": {"name":"Devin / abonnement","url":None,"dashboard":"https://app.devin.ai/"},
    "other": {"name":"Autre (manuel)","url":None,"dashboard":None},
}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class ProviderError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def get_json(url, key, provider):
    # All URLs are fixed by code, except bounded pagination on the same origin.
    headers = {"Accept":"application/json","User-Agent":"API-Studio/0.1"}
    headers["x-goog-api-key" if provider == "gemini" else "Authorization"] = key if provider == "gemini" else "Bearer " + key
    try:
        # Never forward a key through redirects or environment proxy settings.
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        with opener.open(urllib.request.Request(url, headers=headers), timeout=12) as res:
            raw = res.read(4_000_001)
            if len(raw) > 4_000_000:
                raise ProviderError("error", "Réponse trop volumineuse")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ProviderError("error", "Format de réponse inattendu")
            return data, {k.lower():v for k,v in res.headers.items()}
    except urllib.error.HTTPError as e:
        status = {401:"unauthorized",403:"forbidden",429:"rate_limited",404:"unsupported",402:"payment_required"}.get(e.code,"error")
        raise ProviderError(status, "HTTP " + str(e.code)) from None
    except (OSError, ValueError):
        raise ProviderError("error", "Connexion ou réponse fournisseur indisponible") from None

def now():
    return datetime.now(timezone.utc).isoformat()

def num(value):
    # Reject bool, NaN and infinity.
    try:
        if isinstance(value,bool) or value is None: return None
        n = float(value)
        return n if 0 <= n < float("inf") else None
    except (TypeError, ValueError): return None

def model_rows(data, provider):
    items = data.get("data", data.get("models"))
    if not isinstance(items,list):
        raise ProviderError("error","Catalogue non reconnu")
    out = []
    for item in items[:2000]:
        if not isinstance(item,dict): continue
        model = item.get("id") or item.get("name")
        if not isinstance(model,str) or not model: continue
        model = model.removeprefix("models/")
        pricing = item.get("pricing")
        free = "unknown"
        if provider == "openrouter":
            if model.endswith(":free") or model == "openrouter/free":
                free = "listed_free"
            elif isinstance(pricing,dict) and (num(pricing.get("prompt")) or num(pricing.get("completion"))):
                free = "listed_paid"
        out.append({"id":model[:300],"name":str(item.get("displayName") or item.get("name") or model)[:300],
                    "free":free,"context":num(item.get("context_length",item.get("inputTokenLimit"))),
                    "methods":[str(x)[:80] for x in item.get("supportedGenerationMethods",[])[:20]] if isinstance(item.get("supportedGenerationMethods"),list) else []})
    return out

def probe(provider, key, fetch=get_json):
    cfg = PROVIDERS[provider]
    result = {"checked_at":now(),"status":"catalog_only","models":[],"quota":{},"note":"","metadata_calls":0}
    if not cfg["url"]:
        result.update(status="manual",note="Suivi manuel : aucun endpoint automatique configuré.")
        return result
    if not key:
        result.update(status="missing",note="Clé non renseignée.")
        return result
    # OpenRouter current-key metadata is authenticated, unlike many public catalogs.
    if provider == "openrouter":
        try:
            result["metadata_calls"] += 1
            payload, _ = fetch("https://openrouter.ai/api/v1/key",key,provider)
            data = payload.get("data",{})
            if not isinstance(data,dict): raise ProviderError("error","Métadonnées non reconnues")
            q = data.get("free_model_daily_requests") or {}
            if not isinstance(q,dict): q = {}
            result["quota"] = {"source":"provider","scope":"compte / quota gratuit déclaré par OpenRouter",
                "daily_limit":num(q.get("limit")),"daily_used":num(q.get("used")),"daily_remaining":num(q.get("remaining")),
                "monthly_spend_usd":num(data.get("usage_monthly")),"total_spend_usd":num(data.get("usage")),
                "key_spending_limit_usd":num(data.get("limit")),"key_spending_remaining_usd":num(data.get("limit_remaining")),
                "expires_at":data.get("expires_at") if isinstance(data.get("expires_at"),str) else None}
            result["status"] = "authenticated"
        except ProviderError as e:
            result.update(status=e.status,note=e.message)
            return result
    try:
        result["metadata_calls"] += 1
        data, headers = fetch(cfg["url"],key,provider)
        models = model_rows(data,provider)
        # Some providers paginate; fetch only same fixed endpoint, at most 5 pages.
        for _ in range(4):
            token = data.get("nextPageToken") if provider == "gemini" else data.get("next_page_token") if provider == "cohere" else None
            if not isinstance(token,str) or not token: break
            param = "pageToken" if provider == "gemini" else "page_token"
            result["metadata_calls"] += 1
            data, _ = fetch(cfg["url"] + "&" + urllib.parse.urlencode({param:token}),key,provider)
            models.extend(model_rows(data,provider))
        result["models"] = list({m["id"]:m for m in models}.values())[:2000]
        if provider == "groq":
            q = {field:num(headers.get(header)) for field,header in [
                ("daily_limit","x-ratelimit-limit-requests"),("daily_remaining","x-ratelimit-remaining-requests"),
                ("minute_token_limit","x-ratelimit-limit-tokens"),("minute_tokens_remaining","x-ratelimit-remaining-tokens")]}
            if any(v is not None for v in q.values()):
                q.update(source="provider",scope="fenêtre rapportée par Groq",reset_requests=headers.get("x-ratelimit-reset-requests"),reset_tokens=headers.get("x-ratelimit-reset-tokens"))
                result["quota"] = q
        result["note"] = "Catalogue reçu ; accès à l’inférence et gratuité non garantis."
        if data.get("nextPageToken") or data.get("next_page_token"):
            result["note"] += " Pagination bornée : catalogue potentiellement partiel."
    except ProviderError as e:
        if result["status"] == "authenticated":
            result["note"] = "Clé reconnue ; catalogue indisponible : " + e.message
        else:
            result.update(status=e.status,note=e.message)
    return result
