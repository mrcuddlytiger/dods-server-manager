"""Server status over the Steam A2S query protocol (map, players)."""

from dataclasses import dataclass, field

import a2s

from dodsm.services.netinfo import server_host
from dodsm.services.profiles import Profile


@dataclass(frozen=True)
class ServerInfo:
    name: str
    map: str
    players: int
    max_players: int
    player_names: list[str] = field(default_factory=list)
    bots: int = 0


def query_server(profile: Profile, timeout: float = 2.0) -> ServerInfo | None:
    """None when the server does not answer (not running, still starting, hibernating-busy)."""
    address = (server_host(profile), profile.game_port)
    try:
        info = a2s.info(address, timeout=timeout)
        names = [p.name for p in a2s.players(address, timeout=timeout) if p.name]
    except (OSError, a2s.BrokenMessageError, a2s.BufferExhaustedError):
        return None
    return ServerInfo(
        name=str(info.server_name),
        map=str(info.map_name),
        players=info.player_count,
        max_players=info.max_players,
        player_names=names,
        bots=int(getattr(info, "bot_count", 0) or 0),
    )
