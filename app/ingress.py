import re
from ipaddress import ip_address
from urllib.parse import urlsplit


def exact_hosts(value):
    hosts = [part.strip().lower() for part in value.split(",") if part.strip()]
    for host in hosts:
        if len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                      for label in host.split(".")):
            raise ValueError("Usa hostname esatti, senza schema, porte o asterischi")
    return list(dict.fromkeys(hosts))


def https_origin(value):
    try:
        url = urlsplit(value.strip())
        host = url.hostname
        if (url.scheme != "https" or not host or url.username is not None or url.password is not None
                or url.path not in {"", "/"} or url.query or url.fragment or not exact_hosts(host)):
            raise ValueError()
        return "https://" + host + (f":{url.port}" if url.port not in {None, 443} else "")
    except ValueError as exc:
        raise ValueError("Indica un’origine HTTPS senza percorso, credenziali o query") from exc


def proxy_ips(value):
    try:
        return list(dict.fromkeys(str(ip_address(part.strip())) for part in value.split(",") if part.strip()))
    except ValueError as exc:
        raise ValueError("Specifica gli IP esatti dei proxy fidati") from exc


def validate_ingress(settings):
    if not (settings.public_base_url or settings.public_hosts or settings.trusted_proxy_ips or settings.enforce_https):
        return
    allowed = set(exact_hosts(settings.allowed_hosts))
    public = set(exact_hosts(settings.public_hosts))
    private = set(exact_hosts(settings.pin_private_hosts))
    if not allowed or not (public | private) <= allowed or public & private or not settings.session_https_only:
        raise ValueError("Configura HTTPS e hostname esatti e distinti per gli ingressi pubblici e PIN")
    if settings.trusted_proxy_ips and not settings.enforce_https:
        raise ValueError("Il proxy fidato richiede il controllo HTTPS")
    proxy_ips(settings.trusted_proxy_ips)
    if settings.public_base_url:
        host = urlsplit(https_origin(settings.public_base_url)).hostname
        if host not in public:
            raise ValueError("L’URL pubblico deve appartenere a un hostname pubblico autorizzato")
