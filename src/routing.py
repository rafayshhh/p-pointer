"""Capability/cost/latency routing with explicit provider disclosure and consent."""
from .providers import Session, ProviderError
from .credentials import load_key


class Router:
    def __init__(self, settings, available=None, session_factory=Session, event=None, ledger=None):
        self.settings = settings
        self.available = available or (lambda profile: bool(load_key(profile.provider)))
        self.factory, self.event, self.ledger = session_factory, event or (lambda e: None), ledger
        self.failed = set()
        self.sessions = []

    def select(self, role, required=frozenset({"vision", "tools"}), exclude=()):
        candidates = []
        for name, profile in self.settings.profiles.items():
            if name in exclude or name in self.failed or not profile.enabled or not required <= profile.capabilities:
                continue
            if profile.provider not in self.settings.authorized_providers or not self.available(profile):
                continue
            candidates.append((name, profile))
        preferred = self.settings.selected if self.settings.routing == "single" else self.settings.roles.get(role, self.settings.selected)
        if self.settings.routing != "auto":
            exact = [(n, p) for n, p in candidates if n == preferred]
            if exact:
                return exact[0]
            if not self.settings.allow_fallback:
                raise ProviderError("route_unavailable")
        if not candidates:
            raise ProviderError("no_authorized_capable_provider")
        return min(candidates, key=lambda item: (-item[1].priority,
            item[1].input_per_million + item[1].output_per_million, item[1].latency_ms, item[0]))

    def session(self, role, required=frozenset({"vision", "tools"}), exclude=()):
        name, profile = self.select(role, required, exclude)
        self.event({"type": "route", "role": role, "provider": profile.provider, "model": profile.model})
        session = self.factory(profile.provider, profile.model, mode=profile.mode,
            timeout=self.settings.timeout, max_context_turns=self.settings.context_turns,
            stream=self.settings.stream, event=self.event, ledger=self.ledger,
            rates=(profile.input_per_million, profile.output_per_million),
            reservation=self.settings.reserve_per_request_usd)
        session.profile_name = name
        self.sessions.append(session)
        return session

    def fallback(self, role, failed, required=frozenset({"vision", "tools"})):
        if not self.settings.allow_fallback:
            raise ProviderError("fallback_not_authorized")
        self.failed.add(failed.profile_name)
        return self.session(role, required)

    def cancel(self):
        for session in self.sessions:
            session.cancel()
