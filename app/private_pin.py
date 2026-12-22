"""PIN credentials are accepted only on an explicitly configured private HTTPS path."""
import hashlib
import re
from ipaddress import ip_address, ip_network

from app.login_guard import LoginGuard, LoginPolicy
from app.security import hash_password, verify_password


PIN_PREFIX = "lmt-private-pin:"
PRIVATE_NETWORKS = tuple(map(ip_network, (
    "127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "100.64.0.0/10", "fc00::/7",
)))
pin_accounts = LoginGuard()
pin_clients = LoginGuard(LoginPolicy(max_failures=30))


class PinLimitReached(ValueError):
    pass


def is_pin(password_hash):
    return password_hash.startswith(PIN_PREFIX)


def make_pin(value):
    if not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError("Il PIN deve contenere esattamente sei cifre")
    if len(set(value)) == 1 or value in {"123456", "654321", "012345", "987654"}:
        raise ValueError("Scegli un PIN meno prevedibile")
    return PIN_PREFIX + hash_password(value)


def configured_private_networks(settings):
    networks = tuple(ip_network(value.strip()) for value in settings.pin_private_networks.split(",") if value.strip())
    if any(not any(net.version == base.version and net.subnet_of(base) for base in PRIVATE_NETWORKS) for net in networks):
        raise ValueError("Le reti PIN devono essere sottoinsiemi di reti private")
    return networks


def private_request(request, settings):
    if not settings.session_https_only or request.url.scheme != "https" or not request.client:
        return False
    hosts = {value.strip().casefold() for value in settings.pin_private_hosts.split(",") if value.strip()}
    host = (request.url.hostname or "").casefold()
    public = {value.strip().casefold() for value in settings.public_hosts.split(",") if value.strip()}
    if host not in hosts or host in public:
        return False
    try:
        client = ip_address(request.client.host)
        if client.version == 6 and client.ipv4_mapped:
            client = client.ipv4_mapped
        return any(client in network for network in configured_private_networks(settings))
    except ValueError:
        return False


def verify_web_secret(password_hash, secret, *, request, settings, username):
    if not is_pin(password_hash):
        return verify_password(password_hash, secret)
    if not private_request(request, settings):
        return False
    if not pin_clients.reserve(request.client.host) or not pin_accounts.reserve(username):
        raise PinLimitReached
    matches = bool(re.fullmatch(r"[0-9]{6}", secret)) and verify_password(password_hash[len(PIN_PREFIX):], secret)
    if matches:
        pin_accounts.record_success(username)
    return matches


def pin_session_key(password_hash):
    return hashlib.sha256(password_hash.encode()).hexdigest() if is_pin(password_hash) else None
