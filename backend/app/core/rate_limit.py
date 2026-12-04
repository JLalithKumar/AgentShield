import ipaddress
import random
from datetime import datetime, timedelta
from typing import Callable, Optional, Set, Tuple
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database.session import get_db
from backend.app.database.models import RateLimitRecord


def _extract_ip_literal(raw_value: str) -> Optional[str]:
    """Parse bare IP, IPv4:port, or [IPv6]:port into a canonical IP string if valid."""
    token = (raw_value or "").strip()
    if not token:
        return None
    if token.startswith("["):
        end = token.find("]")
        if end == -1:
            return None
        candidate = token[1:end]
        rest = token[end + 1 :]
        if rest and not rest.startswith(":"):
            return None
    elif token.count(":") == 1 and "." in token:
        candidate = token.rsplit(":", 1)[0]
    else:
        candidate = token
    try:
        return str(ipaddress.ip_address(candidate.strip()))
    except ValueError:
        return None


def _trusted_proxy_Matchers() -> Tuple[Set[ipaddress.IPv4Address | ipaddress.IPv6Address], Set[ipaddress.IPv4Network | ipaddress.IPv6Network], Set[str]]:
    ips: Set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    nets: Set[ipaddress.IPv4Network | ipaddress.IPv6Network] = set()
    literals: Set[str] = set()
    for entry in settings.get_trusted_proxy_hosts():
        if entry == "*":
            # Never permit unrestricted wildcard trust.
            continue
        if "/" in entry:
            try:
                nets.add(ipaddress.ip_network(entry, strict=False))
                continue
            except ValueError:
                pass
        try:
            ips.add(ipaddress.ip_address(entry))
        except ValueError:
            literals.add(entry)
    return ips, nets, literals


def _is_trusted_proxy(
    host: str,
    ips: Set[ipaddress.IPv4Address | ipaddress.IPv6Address],
    nets: Set[ipaddress.IPv4Network | ipaddress.IPv6Network],
    literals: Set[str],
) -> bool:
    if not host:
        return False
    try:
        ip_obj = ipaddress.ip_address(host)
        return ip_obj in ips or any(ip_obj in net for net in nets)
    except ValueError:
        return host in literals


def get_client_ip(request: Request) -> str:
    """
    Extract the verified client IP address.
    Forwarded headers (X-Forwarded-For / X-Real-IP) are inspected ONLY when the
    immediate peer IP belongs to settings.TRUSTED_PROXY_HOSTS, walking X-Forwarded-For
    from right to left across CloudFront + ALB hops so client spoofing cannot bypass limits.
    """
    peer_raw = ""
    if request.client and isinstance(request.client.host, str):
        peer_raw = request.client.host.strip()
    peer_ip = _extract_ip_literal(peer_raw) or peer_raw

    ips, nets, literals = _trusted_proxy_Matchers()
    if peer_ip and _is_trusted_proxy(peer_ip, ips, nets, literals):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            parts = [part.strip() for part in str(forwarded).split(",") if part.strip()]
            for part in reversed(parts):
                parsed = _extract_ip_literal(part)
                if not parsed:
                    continue
                if not _is_trusted_proxy(parsed, ips, nets, literals):
                    return parsed
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            parsed_real = _extract_ip_literal(str(real_ip))
            if parsed_real:
                return parsed_real
        return peer_ip

    return peer_ip or "127.0.0.1"

def rate_limiter(action: str, max_requests: int, window_seconds: int) -> Callable:
    """
    FastAPI dependency factory providing persistent, database-backed rate limiting
    suitable for serverless environments (Vercel + Neon / SQLite).

    Tracks request counts within a sliding time window per (action, client_ip).
    """
    def check_rate_limit(request: Request, db: Session = Depends(get_db)):
        client_ip = get_client_ip(request)
        rate_key = f"{action}:{client_ip}"
        now = datetime.utcnow()
        window_start = now - timedelta(seconds=window_seconds)

        # Count occurrences in the active time window
        recent_count = (
            db.query(RateLimitRecord)
            .filter(
                RateLimitRecord.key == rate_key,
                RateLimitRecord.created_at >= window_start
            )
            .count()
        )

        if recent_count >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many requests for {action}. Please try again later."
            )

        # Record this request
        record = RateLimitRecord(key=rate_key, created_at=now)
        db.add(record)
        db.commit()

        # Opportunistic cleanup: delete expired records (> 1 hour old) ~5% of requests
        if random.random() < 0.05:
            try:
                one_hour_ago = now - timedelta(hours=1)
                db.query(RateLimitRecord).filter(RateLimitRecord.created_at < one_hour_ago).delete(synchronize_session=False)
                db.commit()
            except Exception:
                pass  # Non-critical background maintenance

    return check_rate_limit
