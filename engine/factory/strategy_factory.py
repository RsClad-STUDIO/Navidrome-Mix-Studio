from engine.strategies.daily_strategy import DailyStrategy
from engine.strategies.discovery_strategy import DiscoveryStrategy
from engine.strategies.favorites_strategy import FavoritesStrategy
from engine.strategies.forgotten_strategy import ForgottenStrategy


class StrategyFactory:
    """厳密なプリセット名から選曲戦略を生成するファクトリ。"""

    PRESET_STRATEGIES = {
        "Daily Mix": DailyStrategy,
        "Favorites Mix": FavoritesStrategy,
        "Discovery Mix": DiscoveryStrategy,
        "Forgotten Favorites": ForgottenStrategy,
    }
    PRESET_NAMES = tuple(PRESET_STRATEGIES)

    @classmethod
    def supports(cls, preset_name: str) -> bool:
        return preset_name in cls.PRESET_STRATEGIES

    @classmethod
    def create(cls, preset_name: str):
        try:
            strategy_type = cls.PRESET_STRATEGIES[preset_name]
        except KeyError as exc:
            raise ValueError(f"Unsupported mix preset: {preset_name}") from exc
        return strategy_type()
