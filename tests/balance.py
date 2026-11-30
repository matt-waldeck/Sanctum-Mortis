"""python -m tests.balance : how far do the bots get?"""
from .bot import play

if __name__ == "__main__":
    for players in (1, 2, 4, 6):
        results = [play(seed, players) for seed in range(12)]
        wins = sum(g.phase == "won" for g in results)
        print(f"{players} player(s): {wins}/12 won, waves {[g.wave for g in results]}, "
              f"lives {[g.lives for g in results]}, "
              f"avg {sum(g.time for g in results) / 12 / 60:.1f} min")
