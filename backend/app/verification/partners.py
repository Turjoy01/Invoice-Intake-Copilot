from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .parsing import normalize_name, normalize_registration


@dataclass(frozen=True)
class Partner:
    partner_code: str
    name: str
    registration_no: str | None
    aliases: tuple[str, ...] = ()

    @classmethod
    def from_api(cls, data: dict) -> "Partner":
        return cls(data["partner_code"], data["name"], data.get("registration_no"), tuple(data.get("aliases") or ()))


@dataclass
class PartnerMatch:
    partner: Partner | None
    method: str
    score: float = 0.0
    candidates: list[str] = field(default_factory=list)


def match_partner(name: str | None, registration: str | None, partners: list[Partner]) -> PartnerMatch:
    reg = normalize_registration(registration)
    if reg:
        for partner in partners:
            if partner.registration_no == reg:
                return PartnerMatch(partner, "registration_number", 1.0)

    if not name:
        return PartnerMatch(None, "none")
    target = normalize_name(name)
    scored: list[tuple[float, Partner]] = []
    for partner in partners:
        names = {normalize_name(n) for n in (partner.name, *partner.aliases)}
        if target in names:
            method = "registration_conflict" if reg and partner.registration_no else "name"
            return PartnerMatch(partner, method, 0.95 if method == "name" else 0.5)
        scored.append((max(SequenceMatcher(None, target, n).ratio() for n in names), partner))

    scored.sort(key=lambda item: item[0], reverse=True)
    if scored and scored[0][0] >= 0.85 and not reg:
        return PartnerMatch(scored[0][1], "fuzzy_name", round(scored[0][0], 2))
    return PartnerMatch(None, "none", candidates=[p.partner_code for s, p in scored[:3] if s >= 0.5])
